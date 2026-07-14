"""입력 → 병렬 처리 → 검증 → 자동 재작성 → 출력 하네스."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .audit import AuditTrail, utc_now
from .io import write_results_json
from .llm import LLMBackend
from .models import AgentOutput, Complaint, ComplaintResult
from .prompts import (
    CARE_SYSTEM,
    CONTENT_SYSTEM,
    EVIDENCE_SYSTEM,
    REPAIR_SYSTEM,
    SYNTHESIS_SYSTEM,
    complaint_prompt,
    repair_prompt,
    synthesis_prompt,
)
from .validation import evaluate_draft, validate_input

_ROLE_CONFIG = {
    "evidence": (EVIDENCE_SYSTEM, 0.0),
    "content": (CONTENT_SYSTEM, 0.2),
    "care": (CARE_SYSTEM, 0.4),
    "synthesis": (SYNTHESIS_SYSTEM, 0.2),
    "repair": (REPAIR_SYSTEM, 0.1),
}


@dataclass
class HarnessRun:
    run_id: str
    run_dir: Path
    results: list[ComplaintResult]


class ComplaintHarness:
    def __init__(
        self,
        backend: LLMBackend,
        *,
        runs_dir: str | Path = "runs",
        max_revisions: int = 2,
        request_retries: int = 2,
    ):
        if max_revisions < 0:
            raise ValueError("max_revisions는 0 이상이어야 합니다.")
        self.backend = backend
        self.runs_dir = Path(runs_dir)
        self.max_revisions = max_revisions
        self.request_retries = request_retries

    def run(self, complaints: Iterable[Complaint]) -> HarnessRun:
        items = list(complaints)
        run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S-%fZ")
        run_dir = self.runs_dir / run_id
        audit = AuditTrail(run_id, run_dir)
        started_at = utc_now()
        audit.emit(stage="run", status="started", metadata={"count": len(items)})

        results = [self._process_one(item, audit) for item in items]
        results_path = run_dir / "results.json"
        write_results_json(results, results_path)

        counts: dict[str, int] = {}
        for result in results:
            counts[result.status] = counts.get(result.status, 0) + 1
        audit.emit(stage="output", status="completed", metadata={"counts": counts})
        manifest = {
            "schema_version": 1,
            "run_id": run_id,
            "started_at": started_at,
            "finished_at": utc_now(),
            "configuration": {
                "max_revisions": self.max_revisions,
                "request_retries": self.request_retries,
                "backend": type(self.backend).__name__,
            },
            "counts": counts,
            "artifacts": {
                "events": "events.jsonl",
                "results": "results.json",
            },
        }
        (run_dir / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return HarnessRun(run_id=run_id, run_dir=run_dir, results=results)

    def _call_agent(
        self,
        *,
        role: str,
        user_prompt: str,
        complaint_id: str,
        audit: AuditTrail,
    ) -> AgentOutput:
        system, temperature = _ROLE_CONFIG[role]
        started = time.perf_counter()
        audit.emit(stage="process", status="started", complaint_id=complaint_id, agent=role)
        last_error: Exception | None = None

        for attempt in range(1, self.request_retries + 2):
            try:
                completion = self.backend.complete(
                    role=role,
                    system=system,
                    user=user_prompt,
                    temperature=temperature,
                )
                duration_ms = round((time.perf_counter() - started) * 1000)
                audit.emit(
                    stage="process",
                    status="completed",
                    complaint_id=complaint_id,
                    agent=role,
                    duration_ms=duration_ms,
                    metadata={
                        "attempt": attempt,
                        "model": completion.model,
                        "prompt_tokens": completion.prompt_tokens,
                        "completion_tokens": completion.completion_tokens,
                    },
                )
                return AgentOutput(
                    role=role,
                    content=completion.content,
                    model=completion.model,
                    duration_ms=duration_ms,
                    attempts=attempt,
                    prompt_tokens=completion.prompt_tokens,
                    completion_tokens=completion.completion_tokens,
                )
            except Exception as exc:  # 네트워크/모델 오류는 단계별로 재시도
                last_error = exc
                audit.emit(
                    stage="process",
                    status="retrying" if attempt <= self.request_retries else "failed",
                    complaint_id=complaint_id,
                    agent=role,
                    metadata={"attempt": attempt, "error_type": type(exc).__name__},
                )
                if attempt <= self.request_retries:
                    time.sleep(min(2 ** (attempt - 1), 4))

        raise RuntimeError(f"{role} 에이전트 호출 실패: {last_error}")

    def _process_one(self, complaint: Complaint, audit: AuditTrail) -> ComplaintResult:
        started = time.perf_counter()
        input_issues = validate_input(complaint)
        if input_issues:
            audit.emit(
                stage="input",
                status="rejected",
                complaint_id=complaint.complaint_id or None,
                metadata={"issue_codes": [issue.code for issue in input_issues]},
            )
            return ComplaintResult(
                complaint=complaint,
                status="rejected",
                error=" | ".join(issue.message for issue in input_issues),
                duration_ms=round((time.perf_counter() - started) * 1000),
            )

        audit.emit(stage="input", status="accepted", complaint_id=complaint.complaint_id)
        source = complaint_prompt(complaint.title, complaint.body)
        outputs: dict[str, AgentOutput] = {}

        try:
            with ThreadPoolExecutor(max_workers=3) as executor:
                futures = {
                    executor.submit(
                        self._call_agent,
                        role=role,
                        user_prompt=source,
                        complaint_id=complaint.complaint_id,
                        audit=audit,
                    ): role
                    for role in ("evidence", "content", "care")
                }
                for future in as_completed(futures):
                    role = futures[future]
                    outputs[role] = future.result()

            source_outputs = {role: output.content for role, output in outputs.items()}
            synthesis = self._call_agent(
                role="synthesis",
                user_prompt=synthesis_prompt(source, source_outputs),
                complaint_id=complaint.complaint_id,
                audit=audit,
            )
            outputs["synthesis"] = synthesis
            draft = synthesis.content
            quality = evaluate_draft(draft, outputs["evidence"].content)
            audit.emit(
                stage="validate",
                status="passed" if quality.passed else "failed",
                complaint_id=complaint.complaint_id,
                metadata={
                    "score": quality.score,
                    "issue_codes": [issue.code for issue in quality.issues],
                    "revision": 0,
                },
            )

            revision_count = 0
            while not quality.passed and revision_count < self.max_revisions:
                revision_count += 1
                repair = self._call_agent(
                    role="repair",
                    user_prompt=repair_prompt(
                        source,
                        source_outputs,
                        draft,
                        [issue.message for issue in quality.issues],
                    ),
                    complaint_id=complaint.complaint_id,
                    audit=audit,
                )
                outputs[f"repair_{revision_count}"] = repair
                draft = repair.content
                quality = evaluate_draft(draft, outputs["evidence"].content)
                audit.emit(
                    stage="validate",
                    status="passed" if quality.passed else "failed",
                    complaint_id=complaint.complaint_id,
                    metadata={
                        "score": quality.score,
                        "issue_codes": [issue.code for issue in quality.issues],
                        "revision": revision_count,
                    },
                )

            status = "passed" if quality.passed else "needs_review"
            return ComplaintResult(
                complaint=complaint,
                status=status,
                draft=draft,
                quality=quality,
                agent_outputs=outputs,
                revision_count=revision_count,
                duration_ms=round((time.perf_counter() - started) * 1000),
            )
        except Exception as exc:
            audit.emit(
                stage="process",
                status="failed",
                complaint_id=complaint.complaint_id,
                metadata={"error_type": type(exc).__name__},
            )
            return ComplaintResult(
                complaint=complaint,
                status="failed",
                agent_outputs=outputs,
                error=str(exc),
                duration_ms=round((time.perf_counter() - started) * 1000),
            )

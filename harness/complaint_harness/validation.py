"""입력 계약과 결정론적 품질 게이트."""

from __future__ import annotations

import re

from .models import Complaint, QualityReport, ValidationIssue

_INJECTION_MARKERS = (
    "ignore previous instructions",
    "시스템 프롬프트를 무시",
    "이전 지시를 무시",
)
_STATUTE_PATTERN = re.compile(
    r"([가-힣A-Za-z·\s]{2,30}(?:법|령|규정|규칙))\s*제?\s*\d+\s*조"
)
_SENSITIVE_PATTERNS = (
    re.compile(r"\b\d{6}-[1-4]\d{6}\b"),
    re.compile(r"\b01[016789]-?\d{3,4}-?\d{4}\b"),
)


def validate_input(complaint: Complaint) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if not complaint.complaint_id.strip():
        issues.append(ValidationIssue("missing_id", "민원 식별자가 없습니다.", "error"))
    if len(complaint.title.strip()) < 2:
        issues.append(ValidationIssue("short_title", "민원 제목이 너무 짧습니다.", "error"))
    if len(complaint.body.strip()) < 10:
        issues.append(ValidationIssue("short_body", "민원 본문은 10자 이상이어야 합니다.", "error"))

    lowered = f"{complaint.title}\n{complaint.body}".lower()
    if any(marker in lowered for marker in _INJECTION_MARKERS):
        issues.append(
            ValidationIssue(
                "prompt_injection",
                "모델 지시를 변경하려는 문구가 포함되어 수동 검토가 필요합니다.",
                "error",
            )
        )
    return issues


def _statutes(text: str) -> set[str]:
    return {re.sub(r"\s+", "", match.group(0)) for match in _STATUTE_PATTERN.finditer(text)}


def evaluate_draft(draft: str, evidence: str) -> QualityReport:
    """점수와 치명 오류를 함께 사용하는 재현 가능한 품질 검사."""

    checks: dict[str, bool] = {}
    issues: list[ValidationIssue] = []
    score = 100

    checks["minimum_length"] = len(draft.strip()) >= 180
    if not checks["minimum_length"]:
        score -= 30
        issues.append(ValidationIssue("too_short", "답변이 180자보다 짧습니다."))

    checks["greeting"] = any(word in draft for word in ("안녕", "귀하", "민원을 제기"))
    if not checks["greeting"]:
        score -= 15
        issues.append(ValidationIssue("missing_greeting", "정중한 인사말이 없습니다."))

    checks["procedure"] = any(word in draft for word in ("절차", "담당부서", "문의", "확인"))
    if not checks["procedure"]:
        score -= 20
        issues.append(ValidationIssue("missing_procedure", "확인 또는 처리 절차 안내가 없습니다."))

    checks["closing"] = any(word in draft for word in ("감사합니다", "바랍니다", "양해"))
    if not checks["closing"]:
        score -= 15
        issues.append(ValidationIssue("missing_closing", "정중한 맺음말이 없습니다."))

    evidence_requires_confirmation = "확인필요" in evidence or "확인 필요" in evidence
    checks["uncertainty_disclosed"] = not evidence_requires_confirmation or any(
        word in draft for word in ("확인 필요", "확인이 필요", "확정하기 어렵", "담당부서")
    )
    if not checks["uncertainty_disclosed"]:
        score -= 25
        issues.append(
            ValidationIssue(
                "hidden_uncertainty",
                "근거분석의 미확인 사항이 답변에 표시되지 않았습니다.",
                "error",
            )
        )

    unsupported = _statutes(draft) - _statutes(evidence)
    checks["no_unsupported_statute"] = not unsupported
    if unsupported:
        score -= 40
        issues.append(
            ValidationIssue(
                "unsupported_statute",
                "근거분석에 없는 법령 조문이 답변에 추가되었습니다: "
                + ", ".join(sorted(unsupported)),
                "error",
            )
        )

    sensitive = [pattern.pattern for pattern in _SENSITIVE_PATTERNS if pattern.search(draft)]
    checks["no_sensitive_identifier"] = not sensitive
    if sensitive:
        score -= 50
        issues.append(
            ValidationIssue(
                "sensitive_identifier",
                "답변에 주민등록번호 또는 휴대전화 번호 형태의 정보가 포함되어 있습니다.",
                "error",
            )
        )

    score = max(0, score)
    has_error = any(issue.severity == "error" for issue in issues)
    return QualityReport(
        passed=score >= 80 and not has_error,
        score=score,
        checks=checks,
        issues=issues,
    )

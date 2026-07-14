"""내용 원문을 남기지 않는 단계별 실행 감사 로그."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditTrail:
    def __init__(self, run_id: str, run_dir: Path):
        self.run_id = run_id
        self.run_dir = run_dir
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.run_dir / "events.jsonl"
        self._lock = threading.Lock()

    def emit(
        self,
        *,
        stage: str,
        status: str,
        complaint_id: str | None = None,
        agent: str | None = None,
        duration_ms: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            event = {
                "timestamp": utc_now(),
                "run_id": self.run_id,
                "complaint_id": complaint_id,
                "stage": stage,
                "agent": agent,
                "status": status,
                "duration_ms": duration_ms,
                "metadata": metadata or {},
            }
            line = json.dumps(event, ensure_ascii=False) + "\n"
            with self.events_path.open("a", encoding="utf-8") as stream:
                stream.write(line)

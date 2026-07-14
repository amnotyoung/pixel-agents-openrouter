"""하네스 내부에서 공유하는 데이터 모델."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Complaint:
    complaint_id: str
    title: str
    body: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Completion:
    content: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


@dataclass
class AgentOutput:
    role: str
    content: str
    model: str
    duration_ms: int
    attempts: int
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    severity: str = "warning"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class QualityReport:
    passed: bool
    score: int
    checks: dict[str, bool]
    issues: list[ValidationIssue] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "score": self.score,
            "checks": self.checks,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class ComplaintResult:
    complaint: Complaint
    status: str
    draft: str = ""
    quality: QualityReport | None = None
    agent_outputs: dict[str, AgentOutput] = field(default_factory=dict)
    revision_count: int = 0
    error: str | None = None
    duration_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "complaint": self.complaint.to_dict(),
            "status": self.status,
            "draft": self.draft,
            "quality": self.quality.to_dict() if self.quality else None,
            "agent_outputs": {
                key: value.to_dict() for key, value in self.agent_outputs.items()
            },
            "revision_count": self.revision_count,
            "error": self.error,
            "duration_ms": self.duration_ms,
        }

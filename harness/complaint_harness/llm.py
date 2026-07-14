"""OpenRouter와 결정론적 데모 백엔드."""

from __future__ import annotations

import os
from typing import Protocol

from .models import Completion


class LLMBackend(Protocol):
    def complete(
        self,
        *,
        role: str,
        system: str,
        user: str,
        temperature: float,
    ) -> Completion: ...


class OpenRouterBackend:
    """OpenAI 호환 SDK를 사용하는 OpenRouter 어댑터."""

    def __init__(self, model: str = "openrouter/auto", api_key: str | None = None):
        key = api_key or os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise ValueError("OPENROUTER_API_KEY가 설정되지 않았습니다.")

        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - 설치 안내용 방어 코드
            raise RuntimeError("먼저 `pip install -e .`를 실행하세요.") from exc

        self.model = model
        self.client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=key,
            timeout=60.0,
            max_retries=0,
            default_headers={
                "X-Title": "Complaint Quality Harness",
            },
        )

    def complete(
        self,
        *,
        role: str,
        system: str,
        user: str,
        temperature: float,
    ) -> Completion:
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        content = response.choices[0].message.content or ""
        usage = response.usage
        return Completion(
            content=content.strip(),
            model=response.model or self.model,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) if usage else 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) if usage else 0,
        )


class MockBackend:
    """API 키 없이 전체 검증·재작성 흐름을 재현하는 데모 백엔드."""

    model = "mock/deterministic"

    def complete(
        self,
        *,
        role: str,
        system: str,
        user: str,
        temperature: float,
    ) -> Completion:
        del system, temperature
        if role == "evidence":
            content = (
                "[확인된 근거] 민원인이 제공한 제목과 본문을 기준으로 사실관계를 "
                "구분해 답변해야 합니다.\n[확인필요] 구체적인 적용 규정과 소관 부서는 "
                "담당부서 확인이 필요합니다.\n[답변 제한사항] 확인되지 않은 조문과 "
                "연락처를 임의로 제시하지 않습니다."
            )
        elif role == "content":
            content = (
                "(질문 1) 민원 내용에 대한 처리 기준과 절차는 무엇인지 문의하고 있습니다.\n"
                "- 답변 핵심: 현재 확인 가능한 범위와 후속 확인 절차를 나눠 안내합니다.\n"
                "- 추가 확인: 세부 사실관계와 소관 부서의 최종 판단이 필요합니다."
            )
        elif role == "care":
            content = (
                "[인사말] 민원을 제기해 주신 점에 감사드립니다.\n"
                "[절차 안내] 확인 가능한 사항과 추가 확인사항을 구분합니다.\n"
                "[담당부서 확인 안내] 소관 부서에 사실관계와 적용 기준을 확인하도록 안내합니다.\n"
                "[맺음말] 안내가 도움이 되기를 바랍니다."
            )
        elif role == "synthesis":
            # 첫 초안은 의도적으로 짧다. 품질 게이트가 재작성 경로를 실행한다.
            content = "문의하신 사항은 담당부서의 확인이 필요합니다."
        elif role == "repair":
            content = (
                "안녕하십니까. 귀하께서 보내주신 민원은 처리 기준과 후속 절차에 관한 "
                "문의로 이해됩니다. 먼저 제출하신 제목과 본문을 기준으로 확인한 결과, "
                "현재 자료만으로는 구체적인 적용 규정과 소관 부서를 확정하기 어렵습니다. "
                "따라서 확인되지 않은 법령 조문이나 연락처를 임의로 안내하지 않고, "
                "확인 가능한 범위에서 절차를 설명드립니다.\n\n"
                "민원 내용의 세부 사실관계와 적용 기준은 관련 자료를 보유한 소관 담당부서의 "
                "검토가 필요합니다. 담당부서에 민원 신청번호와 관련 자료를 함께 제시하여 "
                "적용 기준, 처리 일정 및 추가 제출자료 여부를 확인해 주시기 바랍니다. "
                "담당부서가 확정되지 않은 경우에는 민원을 접수한 기관의 민원 담당 창구를 "
                "통해 소관 부서 배정을 요청하실 수 있습니다.\n\n"
                "정확한 답변을 위해 추가 확인이 필요한 점을 양해해 주시기 바라며, "
                "위 안내가 민원 처리에 도움이 되기를 바랍니다. 감사합니다."
            )
        else:  # pragma: no cover - 새 역할 추가 시 즉시 눈에 띄게 실패
            raise ValueError(f"알 수 없는 mock 역할: {role}\n{user[:80]}")

        return Completion(content=content, model=self.model)

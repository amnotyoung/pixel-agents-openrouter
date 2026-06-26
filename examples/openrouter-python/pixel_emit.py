# -*- coding: utf-8 -*-
"""Pixel Agents 시각화 계측 헬퍼 (옵션, 부가 기능)
================================================
환경변수 ``PIXEL_AGENTS=1`` 일 때만 동작한다. ``~/.pixel-agents/server.json``
에서 포트/토큰을 읽어 Pixel Agents 서버의 hook 엔드포인트로 에이전트 활동
이벤트를 POST한다. 서버가 없거나 비활성화면 모든 함수는 조용히 no-op 이라
원본 스크립트 실행에는 전혀 영향을 주지 않는다.

표준 라이브러리만 사용한다(추가 설치 불필요).

연동 방법
---------
1) Pixel Agents 서버를 'openrouter' provider 로 기동::

       PIXEL_AGENTS_PROVIDER=openrouter node dist/cli.js --port 3100

2) 브라우저로 http://127.0.0.1:3100 접속 → 설정에서 **Watch All Sessions** 켜기
   (openrouter 세션은 추적 디렉터리가 없어 이 토글이 있어야 캐릭터가 뜬다).

3) 계측된 스크립트를 ``PIXEL_AGENTS=1`` 로 실행::

       PIXEL_AGENTS=1 python 민원_초안_멀티에이전트.py --limit 1

이벤트 모델
-----------
- ``session_start`` 는 캐릭터를 곧바로 띄우지 않는다(pending). 첫 ``tool_start``
  가 도착해야 캐릭터가 사무실에 등장한다.
- ``tool_start`` → 캐릭터가 책상에서 작업(타이핑/읽기) 애니메이션.
- ``tool_end`` + ``turn_end`` → 작업 종료 → idle.
- ``session_end`` → 캐릭터 퇴장.
"""

import json
import os
import urllib.request
from pathlib import Path

_ENABLED = os.environ.get("PIXEL_AGENTS") not in (None, "", "0", "false", "False")
_PROVIDER_ID = "openrouter"
_SERVER_JSON = Path.home() / ".pixel-agents" / "server.json"

# 서버 설정은 게으르게(첫 사용 시점에) 읽어 캐시한다. 서버가 스크립트보다
# 늦게 떠도 첫 이벤트 전에만 server.json 이 있으면 연결된다.
_server = None  # (port, token) once resolved


def _resolve_server():
    global _server
    if _server is not None:
        return _server
    try:
        cfg = json.loads(_SERVER_JSON.read_text(encoding="utf-8"))
        _server = (cfg["port"], cfg["token"])
    except Exception:
        _server = None
    return _server


def _post(payload):
    if not _ENABLED:
        return
    server = _resolve_server()
    if not server:
        return
    port, token = server
    try:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/hooks/{_PROVIDER_ID}",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
            method="POST",
        )
        urllib.request.urlopen(req, timeout=1.0).read()
    except Exception:
        # 시각화는 부가 기능 — 절대 본 작업을 막지 않는다.
        pass


def session_start(session_id, agent_name, cwd=None):
    _post(
        {
            "hook_event_name": "SessionStart",
            "session_id": session_id,
            "agent_name": agent_name,
            "cwd": cwd or os.getcwd(),
        }
    )


def tool_start(session_id, tool_name, tool_input=None):
    _post(
        {
            "hook_event_name": "PreToolUse",
            "session_id": session_id,
            "tool_name": tool_name,
            "tool_input": tool_input or {},
            "cwd": os.getcwd(),
        }
    )


def tool_end(session_id):
    _post({"hook_event_name": "PostToolUse", "session_id": session_id})


def turn_end(session_id, awaiting=False):
    if awaiting:
        _post(
            {
                "hook_event_name": "Notification",
                "session_id": session_id,
                "notification_type": "idle_prompt",
            }
        )
    else:
        _post({"hook_event_name": "Stop", "session_id": session_id})


def session_end(session_id, reason="exit"):
    _post(
        {"hook_event_name": "SessionEnd", "session_id": session_id, "reason": reason}
    )

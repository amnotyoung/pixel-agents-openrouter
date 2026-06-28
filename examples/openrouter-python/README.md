# OpenRouter Python 멀티에이전트 → Pixel Agents 시각화

OpenRouter(OpenAI 호환)로 돌아가는 **임의의 파이썬 멀티에이전트 프로그램**의 실행
과정을 Pixel Agents 오피스에 캐릭터로 띄우는 예제다. Pixel Agents는 순수 관찰자라
모델을 직접 돌리지 않는다 — 프로그램이 자기 활동을 hook 이벤트로 서버에 POST하면,
`openrouter` provider가 이를 정규화해 캐릭터 lifecycle/애니메이션으로 바꾼다.

```
파이썬 프로그램 ──(hook POST)──> Pixel Agents 서버(openrouter provider) ──> 오피스 캐릭터
   pixel_emit.py                  /api/hooks/openrouter
```

## 구성요소

- **`pixel_emit.py`** — 표준 라이브러리만 쓰는 얇은 계측 헬퍼(추가 설치 없음).
  `~/.pixel-agents/server.json`에서 포트/토큰을 읽어 hook을 POST한다.
  `PIXEL_AGENTS=1`일 때만 동작하고, 서버가 없으면 조용히 no-op이라 원본 실행에
  영향이 0이다.
- **서버 측 `openrouter` provider** — `server/src/providers/hook/openrouter/`.
  tool 이름(`analyze`/`draft`/`compose`/`synthesize`)을 한글 상태 텍스트로 매핑하고,
  `readingTools={analyze}`로 읽기 vs 타이핑 애니메이션을 정한다.

## 사용법

### 1. 서버를 `openrouter` provider로 기동

```bash
cd <pixel-agents>
node esbuild.js && npm run build:webview      # 최초 1회 빌드
PIXEL_AGENTS_PROVIDER=openrouter node dist/cli.js --port 3100
```

### 2. 브라우저 접속 + Watch All Sessions 켜기

`http://127.0.0.1:3100` → 설정(⚙) → **Watch All Sessions** ON.
`openrouter` 세션은 추적 디렉터리가 없어 이 토글이 있어야 캐릭터가 등장한다.

### 3. 파이썬 프로그램 계측

`pixel_emit.py`를 프로그램과 같은 폴더에 두고, 에이전트 활동 경계에 호출을 넣는다.

```python
import pixel_emit

# 에이전트마다 고정 session_id + tool 이름(analyze=읽기, 그 외=타이핑)
pixel_emit.session_start("agent-A", "근거분석가")   # 캐릭터는 첫 tool_start 에서 등장

pixel_emit.tool_start("agent-A", "analyze", {"topic": "..."})
# ... 실제 LLM 호출 ...
pixel_emit.tool_end("agent-A")
pixel_emit.turn_end("agent-A")                      # idle 전환

pixel_emit.session_end("agent-A")                   # 캐릭터 퇴장
```

여러 에이전트를 각각 다른 `session_id`로 동시에 `tool_start`하면, 그 캐릭터들이
사무실에서 **동시에** 타이핑한다(병렬 워커 시각화).

### 4. 실행

```bash
PIXEL_AGENTS=1 python your_program.py
```

## 이벤트 → 캐릭터 매핑

| pixel_emit 호출                                  | hook 이벤트                          | 오피스 효과                      |
| ------------------------------------------------ | ------------------------------------ | -------------------------------- |
| `session_start(sid, name)`                       | `SessionStart`(+`agent_name`)        | 라벨 등록(pending, 아직 안 보임) |
| `tool_start(sid, tool, input)`                   | `PreToolUse`                         | 캐릭터 등장 + 작업 애니메이션    |
| `tool_end(sid)`                                  | `PostToolUse`                        | 현재 작업 종료                   |
| `turn_end(sid)` / `turn_end(sid, awaiting=True)` | `Stop` / `Notification(idle_prompt)` | idle(완료 체크 / "대기" 라벨)    |
| `session_end(sid)`                               | `SessionEnd`                         | 캐릭터 퇴장                      |

## 워크드 예제: 민원 답변 멀티에이전트

이 폴더의 [`민원_초안_멀티에이전트.py`](민원_초안_멀티에이전트.py)는 **A 근거분석 · B 내용작성 · C 응대**(3개 병렬)
**→ D 종합**(join) 구조다. 4개의 고정 캐릭터(`minwon-A`..`minwon-D`)로 계측하면,
민원 1건마다 A·B·C가 동시에 타이핑 → 각자 idle → D가 타이핑 → idle 의 리듬이 보인다.

크레딧/네트워크 없이 시각화만 데모하려면 `--mock`:

```bash
PIXEL_AGENTS=1 python 민원_초안_멀티에이전트.py --limit 1 --mock
```

`--limit N`은 앞 N건만 처리(얇은 슬라이스), `--mock`은 OpenRouter 호출 없이 더미
결과로 파이프라인만 돌린다(결과는 `민원_초안_결과_mock.xlsx`에 저장, 실제 결과 파일
미덮어쓰기).

> 참고: 40건 배치를 실제로 돌리면 idle 전환마다 알림음이 울린다. 거슬리면 설정에서
> 사운드를 끈다.

# 민원 답변 품질보증 멀티에이전트 하네스

> 행정안전부 AI 전문인재 8차수 과제 — 기존 6차수 민원 초안 멀티에이전트를
> **입력 → 처리 → 검증 → 출력** 업무 하네스로 고도화한 프로젝트

## 하네스 주제

민원 제목과 본문을 입력하면 역할이 다른 세 에이전트가 병렬로 분석하고, 종합
에이전트가 답변 초안을 작성한다. 초안은 결정론적 품질 게이트를 통과해야 하며,
실패하면 지적사항을 받은 교정 에이전트가 자동으로 다시 작성한다. 모든 실행은
재현 가능한 실행 단위(`run`)와 감사 로그로 남는다.

이전 버전의 핵심이 멀티에이전트 활동을 화면에 보여주는 것이었다면, 이번 버전의
핵심은 **업무 입력 계약, 단계 분리, 결과 검증, 실패 복구, 실행 추적**이다. 새 하네스는
Pixel Agents를 실행하지 않아도 독립적으로 동작한다.

## 구성 목적

- 역할별 병렬 처리로 근거·질문·응대 관점을 빠짐없이 수집한다.
- LLM이 만든 답변을 곧바로 확정하지 않고 규칙 기반 품질 게이트로 검사한다.
- 짧은 답변, 불확실성 은폐, 근거에 없는 법령 조문, 민감정보 형태 등을 탐지한다.
- 실패 이유를 교정 에이전트에 되돌려 최대 N회 자동 재작성한다.
- 모델, 토큰 수, 재시도, 검증점수, 처리시간을 실행 감사 로그로 남긴다.
- 검증 실패가 계속된 결과는 `needs_review`로 분리해 사람의 최종 확인 대상으로 만든다.

## 전체 구조

```text
JSON / CSV / XLSX
        │
        ▼
① 입력 검증 ── 실패 ───────────────────────────────> rejected
        │ 통과
        ▼
② 병렬 처리 ┌─ 근거분석가: 근거·미확인 사항 분리
             ├─ 질문분석가: 질문·요청사항 분해
             └─ 응대전문가: 어조·절차·맺음말 설계
        │ join
        ▼
③ 종합 에이전트 ───────────────────────────────────> 답변 초안
        │
        ▼
④ 품질 게이트 ── 실패 ─> ⑤ 교정 에이전트 ─> 재검증(최대 N회)
        │ 통과                              │ 계속 실패
        ▼                                   ▼
⑥ 결과·감사 로그 출력                    needs_review
```

구현은 이 저장소의 [`harness/`](harness/) 모듈에 분리되어 있다. 별도 저장소나
Pixel Agents 프로세스 없이 루트 저장소에서 그대로 실행할 수 있다.

| 영역           | 파일                                                       | 역할                               |
| -------------- | ---------------------------------------------------------- | ---------------------------------- |
| 입력/출력      | [`io.py`](harness/complaint_harness/io.py)                 | JSON·CSV·XLSX 입력, JSON·XLSX 결과 |
| 모델 연결      | [`llm.py`](harness/complaint_harness/llm.py)               | OpenRouter와 API 없는 mock 어댑터  |
| 프롬프트       | [`prompts.py`](harness/complaint_harness/prompts.py)       | 역할별 책임과 단계 간 출력 계약    |
| 오케스트레이션 | [`pipeline.py`](harness/complaint_harness/pipeline.py)     | 병렬 실행, 재시도, 종합, 교정 루프 |
| 검증           | [`validation.py`](harness/complaint_harness/validation.py) | 입력 계약과 결정론적 품질 게이트   |
| 추적           | [`audit.py`](harness/complaint_harness/audit.py)           | 단계·상태·모델·토큰·처리시간 JSONL |

## 3분 실행

API 키 없이 전체 흐름을 재현하는 예시다. mock 백엔드는 첫 초안을 의도적으로 짧게
만들어 **검증 실패 → 자동 재작성 → 검증 통과**가 실행 기록에 남도록 한다.

```bash
cd harness
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -e .

python -m complaint_harness.cli \
  --input sample/complaints.json \
  --backend mock \
  --limit 1 \
  --output 민원_답변_결과.xlsx
```

실행 예시:

```text
실행 완료: 20260714T144841-407428Z
결과: passed=1
감사 로그: .../harness/runs/20260714T144841-407428Z
Excel 출력: .../harness/민원_답변_결과.xlsx
```

실제 OpenRouter 모델을 사용할 때:

```bash
export OPENROUTER_API_KEY="sk-or-..."
export OPENROUTER_MODEL="openrouter/auto"   # 원하는 모델 ID로 고정 가능

python -m complaint_harness.cli \
  --input sample/complaints.json \
  --backend openrouter \
  --output 민원_답변_결과.xlsx
```

입력 열 이름은 `complaint_id/title/body` 또는
`민원신청번호/제목/본문`을 사용할 수 있다. 실행 옵션과 상세 출력 형식은
[`harness/README.md`](harness/README.md)에 정리했다.

## 검증 기준과 출력

품질 게이트는 최소 길이, 인사말, 처리 절차, 맺음말, 미확인 사항 공개,
근거분석에 없는 법령 조문 추가 여부, 주민등록번호·휴대전화 번호 형태를 검사한다.
점수 80점 이상이면서 치명 오류가 없어야 `passed`가 된다.

```text
runs/<run-id>/
├── manifest.json   # 실행 설정, 시작·종료 시각, 상태별 건수
├── events.jsonl    # 단계별 상태, 에이전트, 모델, 토큰, 시간(민원 원문 제외)
└── results.json    # 분석 결과, 최종 초안, 품질점수, 재작성 횟수
```

Excel 결과에는 상태, 품질점수, 검증통과 여부, 재작성 횟수, 검증의견과 각
에이전트 결과가 함께 저장된다. `results.json`과 Excel에는 민원 내용에서 파생된
텍스트가 포함될 수 있으므로 실제 업무에서는 접근권한과 보존기간을 별도로 적용해야 한다.

## 테스트

```bash
cd harness
python -m unittest discover -s tests -v
```

테스트는 입력 거부, 근거 없는 조문 탐지, 정상 초안 통과, 검증 실패 후 자동 재작성,
감사 산출물 생성을 확인한다. GitHub Actions에서도 같은 테스트를 실행한다.

## 안전 범위

이 프로젝트는 **답변 초안 작성 보조 도구**다. 현재 품질 게이트는 답변과 근거분석
결과의 일관성을 검사하지만 국가법령정보센터 등 외부 원문으로 법령의 실제 유효성을
확정하지는 않는다. 실제 발송 전에는 담당 공무원이 사실관계, 최신 법령, 소관 부서,
개인정보를 최종 검토해야 한다.

샘플 데이터는 비식별 예시만 사용한다. 실제 민원에는 개인정보가 포함될 수 있으므로
외부 모델로 전송하기 전에 기관의 개인정보 처리기준과 사용 모델·제공자의 데이터
정책을 확인해야 한다.

## 기존 Pixel Agents 구현

아래 내용은 6차수 과제에서 구현한 OpenRouter 에이전트 활동 시각화와 원본
Pixel Agents README다. 새 `harness/`의 실행 필수요소는 아니지만, 선택적 관찰 UI와
포크의 변경 이력을 보존하기 위해 남겨 두었다.

---

> ## 🔱 이 저장소는 포크입니다 — OpenRouter 연동 추가판
>
> 원본 [`pixel-agents-hq/pixel-agents`](https://github.com/pixel-agents-hq/pixel-agents)는
> **Claude Code CLI 전용**입니다. 이 포크는 거기에 **OpenRouter 모델로 도는 에이전트**를
> 붙여 오피스에 시각화합니다. (행안부 AI 전문인재 6차수 과제)
>
> **이 포크에서 새로 추가/수정한 것** (원본 README는 아래에 그대로 보존):
>
> | 영역                       | 파일                                                                                                                                                        | 비고                                                 |
> | -------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------- |
> | OpenRouter provider (신규) | [`server/src/providers/hook/openrouter/openrouter.ts`](server/src/providers/hook/openrouter/openrouter.ts)                                                  | hook 이벤트 정규화                                   |
> | provider 배선              | [`server/src/providers/index.ts`](server/src/providers/index.ts), [`cli.ts`](server/src/cli.ts), [`hookEventHandler.ts`](server/src/hookEventHandler.ts) 외 | `PIXEL_AGENTS_PROVIDER` 선택 + `agentName` 한글 라벨 |
> | 테스트 (신규)              | [`server/__tests__/openrouter.test.ts`](server/__tests__/openrouter.test.ts)                                                                                | provider 단위 테스트                                 |
> | 파이썬 예제 (신규)         | [`examples/openrouter-python/`](examples/openrouter-python/)                                                                                                | 민원 멀티에이전트 + `pixel_emit.py` 계측 헬퍼        |
> | 데모                       | [`demo.gif`](demo.gif), 아래 [Demo](#demo) 섹션                                                                                                             |                                                      |
>
> 동작 방식: Pixel Agents는 순수 관찰자라 모델을 직접 돌리지 않습니다. OpenRouter
> (`https://openrouter.ai/api/v1`)로 도는 멀티에이전트가 자기 활동을 hook으로 POST하면
> `openrouter` provider가 정규화해 캐릭터로 시각화합니다. 전체 안내는
> [examples/openrouter-python/README.md](examples/openrouter-python/README.md) 참고.
>
> _— 아래부터는 원본 Pixel Agents README 원문입니다. —_

---

<h1 align="center">
    <a href="https://github.com/pixel-agents-hq/pixel-agents/discussions">
        <img src="webview-ui/public/banner.png" alt="Pixel Agents">
    </a>
</h1>

<h2 align="center" style="padding-bottom: 20px;">
  The game interface where AI agents build real things
</h2>

<div align="center" style="margin-top: 25px;">

[![version](https://img.shields.io/endpoint?url=https%3A%2F%2Fgist.githubusercontent.com%2Fpablodelucca%2F3cd28398fa4a2c0a636e1d51d41aee39%2Fraw%2Fversion.json)](https://github.com/pixel-agents-hq/pixel-agents/releases)
[![marketplaces](https://img.shields.io/endpoint?url=https%3A%2F%2Fgist.githubusercontent.com%2Fpablodelucca%2F3cd28398fa4a2c0a636e1d51d41aee39%2Fraw%2Finstalls.json)](https://marketplace.visualstudio.com/items?itemName=pablodelucca.pixel-agents)
[![stars](https://img.shields.io/github/stars/pixel-agents-hq/pixel-agents?logo=github&color=0183ff&style=flat)](https://github.com/pixel-agents-hq/pixel-agents/stargazers)
[![license](https://img.shields.io/github/license/pixel-agents-hq/pixel-agents?color=0183ff&style=flat)](https://github.com/pixel-agents-hq/pixel-agents/blob/main/LICENSE)
[![good first issues](https://img.shields.io/github/issues/pixel-agents-hq/pixel-agents/good%20first%20issue?color=7057ff&label=good%20first%20issues)](https://github.com/pixel-agents-hq/pixel-agents/issues?q=is%3Aopen+is%3Aissue+label%3A%22good+first+issue%22)

</div>

<div align="center">
<a href="https://marketplace.visualstudio.com/items?itemName=pablodelucca.pixel-agents">🛒 VS Code Marketplace</a> • <a href="https://github.com/pixel-agents-hq/pixel-agents/discussions">💬 Discussions</a> • <a href="https://github.com/pixel-agents-hq/pixel-agents/issues">🐛 Issues</a> • <a href="CONTRIBUTING.md">🤝 Contributing</a> • <a href="CHANGELOG.md">📋 Changelog</a>
</div>

<br/>

Pixel Agents turns multi-agent AI systems into something you can actually see and manage. Each agent becomes a character in a pixel art office. They walk around, sit at their desk, and visually reflect what they are doing — typing when writing code, reading when searching files, waiting when it needs your attention.

It ships in **two flavors from the same source tree**:

- **VS Code extension** — `pablodelucca.pixel-agents` on the [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=pablodelucca.pixel-agents) and [Open VSX](https://open-vsx.org/extension/pablodelucca/pixel-agents). Agents spawn into VS Code terminals; characters render in the panel area.
- **Standalone CLI** — `npx pixel-agents` runs a local Fastify server and serves the office as a browser SPA. Useful in tmux workflows, remote sessions, or any environment without a desktop VS Code.

Internally, the architecture is fully agent-agnostic and platform-agnostic: a typed `HookProvider` interface defines the integration boundary so adding a new AI tool is a single subdirectory of code. Claude Code is the reference implementation today; Codex, Gemini, Cursor, and others are on the roadmap.

![Pixel Agents screenshot](webview-ui/public/Screenshot.jpg)

## Demo

OpenRouter 모델로 도는 멀티에이전트(근거분석·내용작성·응대 → 종합)가 Pixel Agents 오피스에서 동시에 움직이는 모습:

![Pixel Agents + OpenRouter demo](demo.gif)

연동 방법은 [examples/openrouter-python/](examples/openrouter-python/)를 참고하세요.

## Features

- **One agent, one character** — every Claude Code terminal gets its own animated character
- **Live activity tracking** — characters animate based on what the agent is actually doing (writing, reading, running commands)
- **Office layout editor** — design your office with floors, walls, and furniture using a built-in editor
- **Speech bubbles** — visual indicators when an agent is waiting for input or needs permission
- **Sound notifications** — optional chime when an agent finishes its turn
- **Sub-agent visualization** — Task tool sub-agents spawn as separate characters linked to their parent
- **Persistent layouts** — your office design is saved and shared across VS Code windows
- **External asset directories** — load custom or third-party furniture packs from any folder on your machine
- **Diverse characters** — 6 diverse characters. These are based on the amazing work of [JIK-A-4, Metro City](https://jik-a-4.itch.io/metrocity-free-topdown-character-pack).

<p align="center">
  <img src="webview-ui/public/characters.png" alt="Pixel Agents characters" width="320" height="72" style="image-rendering: pixelated;">
</p>

## Requirements

- VS Code 1.105.0 or later
- [Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) installed and configured
- **Platform**: Windows, Linux, and macOS are supported

## Getting Started

If you just want to use Pixel Agents, the easiest way is to download the [VS Code extension](https://marketplace.visualstudio.com/items?itemName=pablodelucca.pixel-agents). If you want to play with the code, develop, or contribute, then:

### Install from source

```bash
git clone https://github.com/pixel-agents-hq/pixel-agents.git
cd pixel-agents
npm install      # npm workspaces installs root + server + webview-ui in one shot
npm run build
```

Then press **F5** in VS Code to launch the Extension Development Host.

To try the **standalone CLI** locally:

```bash
node dist/cli.js                 # or npx pixel-agents [--port 3100] after publish
```

It starts the Fastify server, opens the webview SPA at `http://localhost:3100`, and (in the same `~/.pixel-agents/` namespace) shares your hooks and layout with the VS Code extension if both are running.

### Browser Preview & Hosted Reports

The browser-preview version of the webview can be built and staged for Vercel separately from the VS Code extension build.

```bash
npm run test
npm run e2e
npm run e2e -- --attach-videos-on-success
npm run vercel:prepare
```

Run `npm run test:report` separately when you want the combined Allure report locally without preparing the full Vercel output.

The staged Vercel output serves the standalone webview at `/webview/` and the Linux Allure report at `/reports/allure/`, combining the `e2e`, `server`, and `webview` suites. The GitHub Actions deploy job expects `VERCEL_TOKEN`, `VERCEL_ORG_ID`, and `VERCEL_PROJECT_ID` secrets.

### Usage

1. Open the **Pixel Agents** panel (it appears in the bottom panel area alongside your terminal)
2. Click **+ Agent** to spawn a new Claude Code terminal and its character. Right-click for the option to launch with `--dangerously-skip-permissions` (bypasses all tool approval prompts)
3. Start coding with Claude — watch the character react in real time
4. Click a character to select it, then click a seat to reassign it
5. Click **Layout** to open the office editor and customize your space

## Layout Editor

The built-in editor lets you design your office:

- **Floor** — Full HSB color control
- **Walls** — Auto-tiling walls with color customization
- **Tools** — Select, paint, erase, place, eyedropper, pick
- **Undo/Redo** — 50 levels with Ctrl+Z / Ctrl+Y
- **Export/Import** — Share layouts as JSON files via the Settings modal

The grid is expandable up to 64×64 tiles. Click the ghost border outside the current grid to grow it.

### Office Assets

All office assets (furniture, floors, walls) are now **fully open-source** and included in this repository under `webview-ui/public/assets/`. No external purchases or imports are needed — everything works out of the box.

Each furniture item lives in its own folder under `assets/furniture/` with a `manifest.json` that declares its sprites, rotation groups, state groups (on/off), and animation frames. Floor tiles are individual PNGs in `assets/floors/`, and wall tile sets are in `assets/walls/`. This modular structure makes it easy to add, remove, or modify assets without touching any code.

To add a new furniture item, create a folder in `webview-ui/public/assets/furniture/` with your PNG sprite(s) and a `manifest.json`, then rebuild. The asset manager (`scripts/asset-manager.html`) provides a visual editor for creating and editing manifests.

To use furniture from an external directory, open Settings → **Add Asset Directory**. See [docs/external-assets.md](docs/external-assets.md) for the full manifest format and how to use third-party asset packs.

Characters are based on the amazing work of [JIK-A-4, Metro City](https://jik-a-4.itch.io/metrocity-free-topdown-character-pack).

## How It Works

Pixel Agents has two parallel detection paths:

- **Hooks mode** (preferred) — Claude Code's official Hooks API POSTs events (`SessionStart`, `PreToolUse`, `Notification`, `Stop`, etc.) to a local Fastify server (`POST /api/hooks/:providerId`). Instant, reliable. Server discovery via `~/.pixel-agents/server.json`.
- **Heuristic mode** (fallback) — Polls JSONL transcript files at `~/.claude/projects/<project-hash>/<session-id>.jsonl`. Used when hooks aren't installed.

A single `HookProvider.normalizeHookEvent(raw)` translates each CLI's hook payload into a canonical `AgentEvent`. The shared `AgentRuntime` dispatches on `AgentEvent.kind`, mutates `AgentStateStore`, and the broadcast layer translates state events into typed `ServerMessage` over the active transport.

The webview runs a lightweight game loop with canvas rendering, BFS pathfinding, and a character state machine (idle → walk → type/read). Everything is pixel-perfect at integer zoom levels. Game state lives in an imperative `OfficeState` class outside React; React components read from it during render but don't own the state.

No modifications to Claude Code are needed — Pixel Agents is purely observational.

## Tech Stack

Four-package monorepo, npm workspaces:

- **`core/`** — TypeScript-only protocol + interfaces (AsyncAPI 3.0 contract, `HookProvider`, `MessageTransport`, `StateAdapter`). Zero runtime side effects.
- **`server/`** — Fastify v5 (HTTP + WebSocket), Vitest. Owns `AgentRuntime`, `AgentStateStore`, `SessionRouter`, `DismissalTracker`, file watching, transcript parsing, providers. Ships the `npx pixel-agents` CLI.
- **`adapters/vscode/`** — VS Code Extension API. Composes `core/` + `server/` for the desktop surface.
- **`webview-ui/`** — React 19, Vite, Canvas 2D. Transport-agnostic (`PostMessageTransport` in VS Code, `WebSocketTransport` in the browser).

Builds: esbuild (extension + CLI + hook scripts), Vite (webview SPA). Tests: Vitest (server + webview unit), Playwright (e2e against real VS Code + standalone Fastify).

## Known Limitations

- **Agent-terminal sync** — the way agents are connected to Claude Code terminal instances is not super robust and sometimes desyncs, especially when terminals are rapidly opened/closed or restored across sessions.
- **Heuristic-based status detection** — Claude Code's JSONL transcript format does not provide clear signals for when an agent is waiting for user input or when it has finished its turn. The current detection is based on heuristics (idle timers, turn-duration events) and often misfires — agents may briefly show the wrong status or miss transitions.
- **Linux/macOS tip** — if you launch VS Code without a folder open (e.g. bare `code` command), agents will start in your home directory. This is fully supported; just be aware your Claude sessions will be tracked under `~/.claude/projects/` using your home directory as the project root.

## Troubleshooting

If your agent appears stuck on idle or doesn't spawn:

1. **Debug View** — In the Pixel Agents panel, click the gear icon (Settings), then toggle **Debug View**. This shows connection diagnostics per agent: JSONL file status, lines parsed, last data timestamp, and file path. If you see "JSONL not found", the extension can't locate the session file.
2. **Debug Console** — If you're running from source (Extension Development Host via F5), open VS Code's **View > Debug Console**. Search for `[Pixel Agents]` to see detailed logs: project directory resolution, JSONL polling status, path encoding mismatches, and unrecognized JSONL record types.

## Where This Is Going

The long-term vision is an interface where managing AI agents feels like playing the Sims, but the results are real things built.

- **Agents as characters** you can see, assign, monitor, and redirect, each with visible roles (designer, coder, writer, reviewer), stats, context usage, and tools.
- **Desks as directories** — drag an agent to a desk to assign it to a project or working directory.
- **An office as a project** — with a Kanban board on the wall where idle agents can pick up tasks autonomously.
- **Deep inspection** — click any agent to see its model, branch, system prompt, and full work history. Interrupt it, chat with it, or redirect it.
- **Token health bars** — rate limits and context windows visualized as in-game stats.
- **Fully customizable** — upload your own character sprites, themes, and office assets. Eventually maybe even move beyond pixel art into 3D or VR.

For this to work, the architecture needs to be modular at every level:

- **Platform-agnostic**: VS Code extension today, Electron app, web app, or any other host environment tomorrow.
- **Agent-agnostic**: Claude Code today, but built to support Codex, OpenCode, Gemini, Cursor, Copilot, and others through composable adapters.
- **Theme-agnostic**: community-created assets, skins, and themes from any contributor.

We're actively working on the core module and adapter architecture that makes this possible. If you're interested to talk about this further, please visit our [Discussions Section](https://github.com/pixel-agents-hq/pixel-agents/discussions).

## Community & Contributing

Use **[Issues](https://github.com/pixel-agents-hq/pixel-agents/issues)** to report bugs or request features. Join **[Discussions](https://github.com/pixel-agents-hq/pixel-agents/discussions)** for questions and conversations.

See [CONTRIBUTING.md](CONTRIBUTING.md) for instructions on how to contribute.

Please read our [Code of Conduct](CODE_OF_CONDUCT.md) before participating.

## Supporting the Project

If you find Pixel Agents useful, consider supporting its development:

<a href="https://github.com/sponsors/pablodelucca">
  <img src="https://img.shields.io/badge/Sponsor-GitHub-ea4aaa?logo=github" alt="GitHub Sponsors">
</a>
<a href="https://ko-fi.com/pablodelucca">
  <img src="https://img.shields.io/badge/Support-Ko--fi-ff5e5b?logo=ko-fi" alt="Ko-fi">
</a>

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=pixel-agents-hq/pixel-agents&type=Date)](https://www.star-history.com/?repos=pixel-agents-hq%2Fpixel-agents&type=date&legend=bottom-right)

## License

This project is licensed under the [MIT License](LICENSE).

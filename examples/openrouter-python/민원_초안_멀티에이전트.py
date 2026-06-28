# -*- coding: utf-8 -*-
"""
민원 답변 초안 생성 — 병렬(Parallel) 멀티 에이전트 시스템
====================================================
구조: 분업 병렬(Parallel Sectioning) + 종합(Aggregator)

                       민원(제목+본문)
                            │  ← 동시 실행
        ┌───────────────────┼───────────────────┐
        ▼                   ▼                   ▼
   A 근거분석가          B 내용작성가         C 응대전문가
   (법령·규정 근거)      (질문별 답변)        (어조·공감·안내)
        └───────────────────┼───────────────────┘
                            ▼  ← join(취합)
                      D 종합 에이전트  →  [최종 답변 초안]

- API: OpenRouter (OpenAI 호환). openai 클라이언트를 OpenRouter 엔드포인트에 연결.
- 병렬: A·B·C 세 에이전트를 ThreadPoolExecutor로 동시 호출 → D가 종합.
- 입력: 1782341096215_file.xlsx  (민원신청번호 / 제목 / 본문)
- 출력: 민원_초안_결과.xlsx

실행 전:
    pip install openai openpyxl python-dotenv
    # .env 파일에 OPENROUTER_API_KEY="sk-or-..." 를 넣어두면 자동 로드된다
    python 민원_초안_멀티에이전트.py
"""

import os
import html
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import openpyxl
from openai import OpenAI
from dotenv import load_dotenv

import pixel_emit  # Pixel Agents 시각화 계측(옵션). PIXEL_AGENTS=1 일 때만 동작.

load_dotenv()  # 같은 폴더의 .env 에서 OPENROUTER_API_KEY 를 불러온다

# ─────────────────────────────────────────────────────────────
# 0. 설정 — 에이전트별 모델 배정 (OpenRouter 모델 표에서 선택)
# ─────────────────────────────────────────────────────────────
#   nvidia/nemotron-3-super-120b-a12b   $0.10 / $0.50
#   google/gemma-4-31b-it               $0.12 / $0.36
#   microsoft/phi-4                     $0.068 / $0.138
#   meta-llama/llama-4-maverick         $0.15 / $0.60
#   mistralai/mistral-small-3.2-24b-instruct  $0.075 / $0.20
#   qwen/qwen3.5-plus-02-15             $0.26 / $1.56
#   google/gemini-2.5-flash             $0.30 / $2.50
# 병렬 워커는 저렴한 모델로, 종합은 품질 좋은 모델로 배정하는 식으로 자유 조합.
DEFAULT_MODEL = "google/gemini-2.5-flash"
MODELS = {
    "근거분석": DEFAULT_MODEL,
    "내용작성": DEFAULT_MODEL,
    "응대": DEFAULT_MODEL,
    "종합": DEFAULT_MODEL,   # 통합 품질이 결과를 좌우 → 가장 좋은 모델 권장
}

INPUT_XLSX = "1782341096215_file.xlsx"
OUTPUT_XLSX = "민원_초안_결과.xlsx"

client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.environ.get("OPENROUTER_API_KEY", ""),
    timeout=60.0,      # 한 호출이 60초 넘으면 끊고 재시도(무한대기 방지)
    max_retries=0,     # 재시도는 아래 Agent.run 에서 직접 제어
)


# ─────────────────────────────────────────────────────────────
# 1. 에이전트 기반 클래스
# ─────────────────────────────────────────────────────────────
class Agent:
    """단일 역할 LLM 에이전트. 역할별 system 프롬프트 + 모델을 가진다."""

    def __init__(self, name, system, model, temperature=0.4, session_id=None, tool="analyze"):
        self.name = name
        self.system = system
        self.model = model
        self.temperature = temperature
        # Pixel Agents 시각화용: 에이전트별 고정 세션 id + 캐릭터 애니메이션을
        # 결정하는 tool 이름(analyze=읽기, 그 외=타이핑).
        self.session_id = session_id
        self.tool = tool

    def run(self, user_prompt, retries=2):
        # 호출 직전 tool_start → 캐릭터가 작업 애니메이션. finally 에서 tool_end +
        # turn_end → idle. 스레드(ThreadPoolExecutor)에서 호출돼도 각자 POST 한다.
        if self.session_id:
            pixel_emit.tool_start(self.session_id, self.tool, {"agent": self.name})
        last_err = None
        try:
            # --mock(또는 PIXEL_AGENTS_MOCK=1): OpenRouter 호출 없이 더미 결과.
            # 크레딧/네트워크 없이 시각화 파이프라인(병렬 타이핑→종합)을 데모.
            if os.environ.get("PIXEL_AGENTS_MOCK") not in (None, "", "0"):
                import random
                time.sleep(random.uniform(1.2, 2.8))  # 병렬 타이핑이 보이도록
                return f"[MOCK] {self.name}: 데모용 더미 결과"
            for attempt in range(retries + 1):
                try:
                    resp = client.chat.completions.create(
                        model=self.model,
                        temperature=self.temperature,
                        messages=[
                            {"role": "system", "content": self.system},
                            {"role": "user", "content": user_prompt},
                        ],
                    )
                    return resp.choices[0].message.content.strip()
                except Exception as e:
                    last_err = e
                    time.sleep(2 * (attempt + 1))
            raise RuntimeError(f"[{self.name}] 호출 실패: {last_err}")
        finally:
            if self.session_id:
                pixel_emit.tool_end(self.session_id)
                pixel_emit.turn_end(self.session_id)


# ─────────────────────────────────────────────────────────────
# 2. 에이전트 정의 — 병렬 워커 3종(A·B·C) + 종합 1종(D)
# ─────────────────────────────────────────────────────────────
agent_evidence = Agent(  # A
    name="근거분석가",
    model=MODELS["근거분석"],
    temperature=0.0,
    session_id="minwon-A",
    tool="analyze",
    system="""너는 공무원 인사 법령 조사관이다. 민원에 답하는 데 필요한 관련 법령·규정·조문을 정리한다.
- 공무원임용령, 공무원 보수규정, 공무원 여비 규정, 공무원임용규칙 등 실제 규정 위주.
- 조문 번호가 불확실하면 '확인필요'로 표기하고 절대 지어내지 마라.
출력:
- [근거] 규정명 제○조: 요지
- [유의] 답변 시 담당부서 최종확인이 필요한 사항""",
)

agent_content = Agent(  # B
    name="내용작성가",
    model=MODELS["내용작성"],
    temperature=0.3,
    session_id="minwon-B",
    tool="draft",
    system="""너는 민원 내용 분석가다. 민원에 담긴 질문을 빠짐없이 식별하고 각 질문에 대한 답변 '핵심 내용'을 정리한다.
- 질문이 여러 개면 질문별로 나눠 답한다.
- 사실로 단정할 수 없는 부분은 '확인필요'로 명시.
출력:
- (질문1) ... → 답변 핵심: ...
- (질문2) ... → 답변 핵심: ...""",
)

agent_care = Agent(  # C
    name="응대전문가",
    model=MODELS["응대"],
    temperature=0.5,
    session_id="minwon-C",
    tool="compose",
    system="""너는 민원 응대 커뮤니케이션 전문가다. 답변의 어조·공감·절차 안내 요소를 설계한다.
- 민원인의 상황·감정을 고려한 정중한 인사말과 맺음말.
- 소관이 다르거나 추가 절차가 필요하면 담당부서(○○과, ☎) 문의 안내 문구.
출력:
- [인사말 제안]
- [절차/담당부서 안내 제안]
- [맺음말 제안]""",
)

agent_synth = Agent(  # D
    name="종합",
    model=MODELS["종합"],
    temperature=0.4,
    session_id="minwon-D",
    tool="synthesize",
    system="""너는 공공기관 민원 답변 최종 작성자다. 세 전문가(근거분석·내용작성·응대)의 결과를 통합해
하나의 완결된 민원 답변 '초안'을 작성한다.
- 정중한 공문 어조: 인사말 → 답변 본문(질문별) → 절차/담당부서 안내 → 맺음말.
- 근거분석 결과에 없는 사실을 새로 단정하지 마라. 불확실하면 담당부서 문의로 안내.
- 세 결과가 상충하면 근거분석가의 법령 근거를 우선한다.
순수 답변문만 출력하라(라벨·메타설명 금지).""",
)


# ─────────────────────────────────────────────────────────────
# 3. 오케스트레이션 — 민원 1건 (A·B·C 병렬 → D 종합)
# ─────────────────────────────────────────────────────────────
def process_complaint(title, body):
    minwon = f"[제목] {title}\n[본문] {body}"
    results = {}

    # ── A·B·C 병렬 실행 (완료되는 순서대로 로그 출력) ──
    print("      ├─ 병렬 시작: A 근거분석 · B 내용작성 · C 응대  (동시 호출)", flush=True)
    t0 = time.time()
    jobs = {
        "근거": (agent_evidence, "A 근거분석"),
        "내용": (agent_content, "B 내용작성"),
        "응대": (agent_care, "C 응대설계"),
    }
    with ThreadPoolExecutor(max_workers=3) as ex:
        future_map = {ex.submit(ag.run, minwon): (key, label)
                      for key, (ag, label) in jobs.items()}
        for fut in as_completed(future_map):
            key, label = future_map[fut]
            results[key] = fut.result()
            print(f"      │    ✓ {label} 완료  ({time.time()-t0:4.1f}s)", flush=True)

    # ── D 종합(join) ──
    print("      ├─ 종합 시작: D 가 A·B·C 결과 통합 중...", flush=True)
    t1 = time.time()
    synth_prompt = (
        f"{minwon}\n\n"
        f"=== [A] 근거분석 결과 ===\n{results['근거']}\n\n"
        f"=== [B] 내용작성 결과 ===\n{results['내용']}\n\n"
        f"=== [C] 응대 설계 결과 ===\n{results['응대']}\n\n"
        f"위 세 결과를 통합해 최종 민원 답변 초안을 작성하라."
    )
    draft = agent_synth.run(synth_prompt)
    print(f"      └─ ✓ D 종합 완료  ({time.time()-t1:4.1f}s)  → 초안 {len(draft)}자", flush=True)

    return {"근거": results["근거"], "내용": results["내용"],
            "응대": results["응대"], "초안": draft}


# ─────────────────────────────────────────────────────────────
# 4. 배치 실행 (40건)
# ─────────────────────────────────────────────────────────────
def main():
    import sys

    # 얇은 슬라이스용: `--limit N` 이면 앞 N건만 처리(예: 데모는 --limit 1).
    # `--mock` 이면 OpenRouter 호출 없이 더미 결과로 시각화만 데모.
    limit = None
    for i, a in enumerate(sys.argv):
        if a == "--limit" and i + 1 < len(sys.argv):
            limit = int(sys.argv[i + 1])
        elif a == "--mock":
            os.environ["PIXEL_AGENTS_MOCK"] = "1"

    # Pixel Agents: A·B·C·D 4개 세션 시작(캐릭터는 첫 tool_start 에서 등장).
    pa_agents = [agent_evidence, agent_content, agent_care, agent_synth]
    for ag in pa_agents:
        pixel_emit.session_start(ag.session_id, ag.name)

    # mock 데모는 실제 결과 파일을 덮어쓰지 않도록 별도 파일에 저장한다.
    out_path = (
        "민원_초안_결과_mock.xlsx"
        if os.environ.get("PIXEL_AGENTS_MOCK") not in (None, "", "0")
        else OUTPUT_XLSX
    )

    try:
        wb = openpyxl.load_workbook(INPUT_XLSX, data_only=True)
        rows = list(wb.active.iter_rows(values_only=True))[1:]  # 헤더 제외
        if limit:
            rows = rows[:limit]

        out = openpyxl.Workbook()
        osh = out.active
        osh.title = "민원초안"
        osh.append(["민원신청번호", "제목", "근거분석", "내용분석", "응대설계", "답변초안"])

        for i, row in enumerate(rows, 1):
            num = row[0]
            title = html.unescape(str(row[1] or ""))   # HTML 엔티티 복원
            body = html.unescape(str(row[2] or ""))
            print(f"\n┌─ [{i}/{len(rows)}] {num}  {title[:34]}", flush=True)

            try:
                _t = time.time()
                r = process_complaint(title, body)
                print(f"      ✅ 저장 완료  (건별 총 {time.time()-_t:4.1f}s)", flush=True)
                osh.append([num, title, r["근거"], r["내용"], r["응대"], r["초안"]])
            except Exception as e:
                print(f"   ⚠ 처리 실패: {e}")
                osh.append([num, title, "", "", "", f"오류: {e}"])

            out.save(out_path)  # 중간 저장(중단 대비)

        print(f"\n완료 → {out_path}")
    finally:
        # 캐릭터 퇴장(정상 종료/중단 모두)
        for ag in pa_agents:
            pixel_emit.session_end(ag.session_id)


if __name__ == "__main__":
    main()

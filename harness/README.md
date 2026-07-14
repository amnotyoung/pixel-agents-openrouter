# 민원 답변 품질보증 멀티에이전트 하네스

> 행정안전부 AI 전문인재 8차수 과제 — 입력 → 처리 → 검증 → 출력이 분리된
> 공공 민원 답변 초안 멀티에이전트 하네스

## 하네스 주제와 목적

민원 제목과 본문을 받아 근거분석·질문분석·응대설계 에이전트가 병렬로 검토하고,
종합 에이전트가 답변 초안을 작성한다. 생성된 답변은 곧바로 출력하지 않고 규칙 기반
품질 게이트로 검사한다. 실패 이유는 교정 에이전트에 다시 전달하며, 정해진 횟수 안에
통과하지 못한 결과는 사람의 검토 대상으로 분리한다.

기존 6차수 구현의 Pixel Agents 시각화 의존성을 제거했다. 이 폴더는 Python과
OpenRouter만으로 독립 실행되며, API 키가 없는 환경에서도 `mock` 백엔드로 전체
업무 흐름과 실패 복구 경로를 재현할 수 있다.

## 전체 구조

```text
JSON / CSV / XLSX 입력
        │
        ▼
입력 계약 검사 ── 오류 ────────────────────────────> rejected
        │
        ▼
┌────────────── 병렬 처리 ──────────────┐
│ 근거분석가 │ 질문분석가 │ 응대전문가 │
└────────────────┬─────────────────────┘
                 ▼
            종합 에이전트
                 │ 초안
                 ▼
            품질 게이트 ── 실패 ─> 교정 에이전트 ─┐
                 │ 통과                          │ 재검증
                 ▼                               ┘
   results.json / Excel / events.jsonl
```

| 모듈                              | 책임                                   |
| --------------------------------- | -------------------------------------- |
| `complaint_harness/io.py`         | JSON·CSV·XLSX 입력 계약과 결과 저장    |
| `complaint_harness/llm.py`        | OpenRouter·결정론적 mock 모델 어댑터   |
| `complaint_harness/prompts.py`    | 역할별 책임과 단계 간 프롬프트 계약    |
| `complaint_harness/pipeline.py`   | 병렬 처리, 요청 재시도, 검증·교정 루프 |
| `complaint_harness/validation.py` | 입력 검증과 결정론적 답변 품질 게이트  |
| `complaint_harness/audit.py`      | 단계별 실행 이벤트 JSONL 감사 기록     |

품질 게이트는 최소 길이, 인사말, 처리 절차, 맺음말, 미확인 사항 공개,
근거분석에 없는 법령 조문, 주민등록번호·휴대전화 번호 형태를 검사한다. 80점 이상이고
치명 오류가 없어야 `passed`가 된다.

## 요구 환경

- Python 3.10 이상
- 실제 모델 실행 시 OpenRouter API 키
- XLSX 입출력 시 `openpyxl`(`pip install -e .`에 포함)

## 설치

```bash
cd harness
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## 입력 형식

JSON, CSV, XLSX를 지원한다. 열 이름은 영문 또는 한글 중 하나를 사용한다.

| 의미   | 허용 열 이름                                     |
| ------ | ------------------------------------------------ |
| 식별자 | `complaint_id`, `id`, `민원신청번호`, `신청번호` |
| 제목   | `title`, `제목`                                  |
| 본문   | `body`, `본문`, `내용`                           |

JSON 예시:

```json
{
  "complaints": [
    {
      "complaint_id": "DEMO-001",
      "title": "교육 이수 인정 기준 문의",
      "body": "외부 교육의 인정 여부와 제출 자료를 알려주시기 바랍니다."
    }
  ]
}
```

식별자가 없거나 제목이 2자 미만이거나 본문이 10자 미만이면 LLM을 호출하지 않고
`rejected`로 기록한다. 모델의 지시를 바꾸려는 전형적인 프롬프트 인젝션 문구도
수동 검토 대상으로 거부한다.

## 실행 모드

### API 없는 재현 모드

```bash
python -m complaint_harness.cli \
  --input sample/complaints.json \
  --backend mock \
  --output 민원_답변_결과.xlsx
```

mock 모드는 모델 품질을 시뮬레이션하려는 기능이 아니라 오케스트레이션과 검증 경로를
항상 같은 결과로 재현하기 위한 데모·테스트 어댑터다.

### OpenRouter 모드

```bash
export OPENROUTER_API_KEY="sk-or-..."
export OPENROUTER_MODEL="openrouter/auto"

python -m complaint_harness.cli \
  --input 민원목록.xlsx \
  --backend openrouter \
  --max-revisions 2 \
  --output 민원_답변_결과.xlsx
```

`OPENROUTER_MODEL`을 지정하지 않으면 `openrouter/auto`를 사용한다. 비용과 결과의
재현성을 엄격히 관리하려면 평가가 끝난 특정 모델 ID로 고정하는 편이 적절하다.
연결 방식은 OpenRouter의 [OpenAI SDK 연동 안내](https://openrouter.ai/docs/guides/community/openai-sdk),
자동 모델 선택은 [Auto Router 안내](https://openrouter.ai/docs/guides/routing/routers/auto-router)를 따른다.

## 명령행 옵션

| 옵션              | 기본값                                    | 설명                            |
| ----------------- | ----------------------------------------- | ------------------------------- |
| `--input`         | 필수                                      | JSON, CSV, XLSX 입력 경로       |
| `--backend`       | `mock`                                    | `mock` 또는 `openrouter`        |
| `--model`         | `OPENROUTER_MODEL` 또는 `openrouter/auto` | OpenRouter 모델 ID              |
| `--runs-dir`      | `runs`                                    | 실행 감사 산출물 루트           |
| `--output`        | 없음                                      | 선택적 Excel 결과 경로          |
| `--limit`         | 전체                                      | 앞 N건만 실행                   |
| `--max-revisions` | `2`                                       | 품질검사 실패 시 자동 교정 횟수 |

## 상태 해석

| 상태           | 의미                                    |
| -------------- | --------------------------------------- |
| `passed`       | 품질점수 80점 이상이며 치명 오류 없음   |
| `needs_review` | 최대 교정 횟수 후에도 품질검사 실패     |
| `rejected`     | 입력 계약 위반으로 모델을 호출하지 않음 |
| `failed`       | 모델·네트워크·프로그램 오류로 처리 실패 |

`events.jsonl`에는 민원 원문이나 답변 원문을 기록하지 않는다. 내용 확인용
`results.json`과 Excel은 별도 접근통제가 필요한 업무 산출물이다.

## 테스트

```bash
python -m unittest discover -s tests -v
```

단위 테스트는 외부 API와 네트워크를 사용하지 않는다.

## 출력 구조

```text
runs/<run-id>/
├── manifest.json   # 실행 설정, 시작·종료 시각, 상태별 건수
├── events.jsonl    # 단계, 상태, 모델, 토큰, 처리시간(민원 원문 제외)
└── results.json    # 분석 결과, 최종 초안, 점수, 재작성 횟수
```

`--output`을 지정하면 같은 결과를 Excel로도 저장한다. `results.json`과 Excel에는
민원에서 파생된 내용이 포함될 수 있으므로 실제 업무에서는 별도 접근통제가 필요하다.

## 안전 범위

이 하네스는 답변 **초안**을 만드는 도구다. 품질 게이트는 답변과 근거분석의
일관성을 검사하지만 외부 법령 원문으로 실제 유효성을 확정하지 않는다. 실제 발송 전
담당자가 최신 법령, 사실관계, 소관 부서, 개인정보를 최종 검토해야 한다. 외부 모델에는
비식별 데이터만 사용하고 기관의 개인정보 처리기준과 모델 제공자의 데이터 정책을
확인해야 한다.

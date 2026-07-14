"""`python -m complaint_harness.cli` 진입점."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from .io import load_complaints, write_results_xlsx
from .llm import MockBackend, OpenRouterBackend
from .pipeline import ComplaintHarness


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="검증과 자동 재작성 루프를 갖춘 민원 답변 하네스"
    )
    parser.add_argument("--input", required=True, help="입력 .json/.csv/.xlsx 경로")
    parser.add_argument(
        "--backend",
        choices=("mock", "openrouter"),
        default="mock",
        help="mock은 API 키 없이 전체 흐름을 재현합니다.",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("OPENROUTER_MODEL", "openrouter/auto"),
        help="OpenRouter 모델 ID",
    )
    parser.add_argument("--runs-dir", default="runs", help="감사 로그 저장 폴더")
    parser.add_argument("--output", help="선택적 Excel 결과 파일(.xlsx)")
    parser.add_argument("--limit", type=int, help="앞 N건만 실행")
    parser.add_argument("--max-revisions", type=int, default=2, help="자동 재작성 최대 횟수")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    complaints = load_complaints(args.input)
    if args.limit is not None:
        if args.limit < 1:
            raise SystemExit("--limit은 1 이상이어야 합니다.")
        complaints = complaints[: args.limit]

    backend = (
        MockBackend()
        if args.backend == "mock"
        else OpenRouterBackend(model=args.model)
    )
    harness = ComplaintHarness(
        backend,
        runs_dir=args.runs_dir,
        max_revisions=args.max_revisions,
    )
    run = harness.run(complaints)

    if args.output:
        output = Path(args.output)
        if output.suffix.lower() != ".xlsx":
            raise SystemExit("--output은 .xlsx 경로여야 합니다.")
        write_results_xlsx(run.results, output)

    counts: dict[str, int] = {}
    for result in run.results:
        counts[result.status] = counts.get(result.status, 0) + 1
    count_text = ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
    print(f"실행 완료: {run.run_id}")
    print(f"결과: {count_text or '입력 0건'}")
    print(f"감사 로그: {run.run_dir.resolve()}")
    if args.output:
        print(f"Excel 출력: {Path(args.output).resolve()}")
    return 0 if not counts.get("failed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

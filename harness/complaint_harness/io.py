"""JSON/CSV/XLSX 입력과 결과 저장."""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Iterable

from .models import Complaint, ComplaintResult

_ID_HEADERS = ("complaint_id", "id", "민원신청번호", "신청번호")
_TITLE_HEADERS = ("title", "제목")
_BODY_HEADERS = ("body", "본문", "내용")


def _value(row: dict[str, object], candidates: tuple[str, ...]) -> str:
    for key in candidates:
        if key in row and row[key] is not None:
            return html.unescape(str(row[key])).strip()
    return ""


def _complaint(row: dict[str, object]) -> Complaint:
    return Complaint(
        complaint_id=_value(row, _ID_HEADERS),
        title=_value(row, _TITLE_HEADERS),
        body=_value(row, _BODY_HEADERS),
    )


def _excel_safe(value: object) -> object:
    """사용자 입력이 Excel 수식으로 실행되지 않도록 문자열 셀을 보호한다."""

    if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def load_complaints(path: str | Path) -> list[Complaint]:
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".json":
        data = json.loads(source.read_text(encoding="utf-8"))
        rows = data["complaints"] if isinstance(data, dict) else data
        return [_complaint(row) for row in rows]

    if suffix == ".csv":
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            return [_complaint(row) for row in csv.DictReader(stream)]

    if suffix == ".xlsx":
        try:
            import openpyxl
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError("XLSX 입력에는 openpyxl이 필요합니다.") from exc
        workbook = openpyxl.load_workbook(source, data_only=True, read_only=True)
        sheet = workbook.active
        values = sheet.iter_rows(values_only=True)
        headers = [str(value or "").strip() for value in next(values)]
        return [_complaint(dict(zip(headers, row))) for row in values]

    raise ValueError("입력 형식은 .json, .csv, .xlsx 중 하나여야 합니다.")


def write_results_json(results: Iterable[ComplaintResult], path: str | Path) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps([result.to_dict() for result in results], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def write_results_xlsx(results: Iterable[ComplaintResult], path: str | Path) -> None:
    try:
        import openpyxl
        from openpyxl.styles import Alignment, Font, PatternFill
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("XLSX 출력에는 openpyxl이 필요합니다.") from exc

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "민원답변"
    headers = [
        "민원신청번호",
        "제목",
        "상태",
        "품질점수",
        "검증통과",
        "재작성횟수",
        "검증의견",
        "근거분석",
        "질문분석",
        "응대설계",
        "최종답변초안",
    ]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="1F4E78")

    for result in results:
        quality = result.quality
        issues = " | ".join(issue.message for issue in quality.issues) if quality else result.error or ""
        row_values = [
            result.complaint.complaint_id,
            result.complaint.title,
            result.status,
            quality.score if quality else "",
            "Y" if quality and quality.passed else "N",
            result.revision_count,
            issues,
            result.agent_outputs.get("evidence").content
            if "evidence" in result.agent_outputs
            else "",
            result.agent_outputs.get("content").content
            if "content" in result.agent_outputs
            else "",
            result.agent_outputs.get("care").content
            if "care" in result.agent_outputs
            else "",
            result.draft,
        ]
        sheet.append([_excel_safe(value) for value in row_values])

    widths = {
        "A": 18,
        "B": 30,
        "C": 14,
        "D": 12,
        "E": 12,
        "F": 12,
        "G": 42,
        "H": 48,
        "I": 48,
        "J": 48,
        "K": 72,
    }
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    sheet.freeze_panes = "A2"

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(target)

"""
수집된 JobRecord 목록을 엑셀(.xlsx)로 내보내는 모듈.
마감 공고는 scraper 단계에서 이미 제외되므로 진행중 공고만 처리한다.

구글 시트 호환 체크리스트:
  - engine: openpyxl (xlsxwriter 사용 안 함)
  - 시트명: ASCII + 숫자만 사용 (특수문자·괄호 제거)
  - 셀 값: None → "", 제어 문자 제거, 문자열 강제 변환
  - 하이퍼링크: cell.hyperlink 미사용 (plain text URL)
  - NaN/inf: 사용 안 함 (openpyxl 직접 작성)
"""

import logging
import re
from datetime import datetime
from pathlib import Path
from typing import List

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from ..models import JobRecord, EXCEL_COLUMNS, STATUS_ACTIVE, STATUS_UNKNOWN
from ..config import OUTPUT_DIR

logger = logging.getLogger(__name__)

# ── 스타일 상수 ───────────────────────────────────────────────────────────────
_FONT       = "Arial"
HEADER_FILL = "4472C4"
HEADER_FONT = "FFFFFF"

STATUS_STYLE = {
    STATUS_ACTIVE:  ("D9EAD3", "274E13"),
    STATUS_UNKNOWN: ("FFF2CC", "7F6000"),
}

# 구글 시트가 거부하는 제어 문자 패턴 (탭·줄바꿈은 허용)
_CTRL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean(value) -> str:
    """
    셀에 쓸 값을 정제한다.
    - None / 빈값 → ""
    - 제어 문자 제거
    - 출력 불가 문자 제거
    - 최종적으로 str 반환
    """
    if value is None:
        return ""
    s = str(value)
    s = _CTRL_CHARS.sub("", s)
    s = "".join(ch for ch in s if ch.isprintable() or ch in ("\n", "\t"))
    return s.strip()


def _auto_fit_column_width(ws) -> None:
    for col_cells in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col_cells[0].column)
        for cell in col_cells:
            if cell.value:
                val_str = str(cell.value)
                line_max = max((len(line) for line in val_str.splitlines()), default=0)
                max_len = max(max_len, line_max)
        ws.column_dimensions[col_letter].width = min(max(max_len + 2, 10), 60)


def export_to_excel(records: List[JobRecord], output_path: Path | None = None) -> Path:
    """
    JobRecord 목록을 엑셀 파일로 저장하고 파일 경로를 반환한다.
    구글 시트 업로드 가능한 표준 xlsx 형식으로 생성된다.
    """
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if output_path is None:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = OUTPUT_DIR / f"wanted_bookmarks_{timestamp}.xlsx"

    wb = openpyxl.Workbook()
    ws = wb.active
    # 시트명: 구글 시트 호환을 위해 ASCII + 숫자만 사용
    ws.title = f"Jobs_{len(records)}"

    _write_header(ws)

    url_col_idx    = EXCEL_COLUMNS.index("공고 URL") + 1
    status_col_idx = EXCEL_COLUMNS.index("공고 상태") + 1

    for row_idx, record in enumerate(records, start=2):
        _write_data_row(
            ws, row_idx,
            record.to_excel_row(),
            record.status,
            url_col_idx,
            status_col_idx,
        )

    _auto_fit_column_width(ws)
    ws.column_dimensions[get_column_letter(url_col_idx)].width    = 45
    ws.column_dimensions[get_column_letter(status_col_idx)].width = 10
    for col_name in ("자격 요건", "주요 업무", "복지"):
        if col_name in EXCEL_COLUMNS:
            cidx = EXCEL_COLUMNS.index(col_name) + 1
            ws.column_dimensions[get_column_letter(cidx)].width = 50

    ws.freeze_panes = "A2"
    wb.save(str(output_path))

    size_kb = Path(output_path).stat().st_size // 1024
    logger.info("엑셀 저장 완료: %s (%d개, %dKB)", output_path, len(records), size_kb)
    return output_path


def _write_header(ws) -> None:
    header_font  = Font(name=_FONT, bold=True, color=HEADER_FONT, size=11)
    header_fill  = PatternFill(fill_type="solid", fgColor=HEADER_FILL)
    header_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for col_idx, col_name in enumerate(EXCEL_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=_clean(col_name))
        cell.font      = header_font
        cell.fill      = header_fill
        cell.alignment = header_align

    ws.row_dimensions[1].height = 22


def _write_data_row(
    ws,
    row_idx: int,
    row_data: dict,
    status: str,
    url_col_idx: int,
    status_col_idx: int,
) -> None:
    data_font  = Font(name=_FONT, size=10)
    data_align = Alignment(vertical="top", wrap_text=True)

    for col_idx, col_name in enumerate(EXCEL_COLUMNS, start=1):
        raw   = row_data.get(col_name, "")
        value = _clean(raw)          # ← 제어 문자 제거 + None 처리
        cell  = ws.cell(row=row_idx, column=col_idx)
        cell.alignment = data_align

        if col_idx == url_col_idx:
            # plain text — 구글 시트가 https:// URL을 자동 클릭 링크로 인식
            cell.value = value
            cell.font  = Font(name=_FONT, size=10, color="1155CC", underline="single")

        elif col_idx == status_col_idx:
            bg, fg = STATUS_STYLE.get(status, ("FFFFFF", "000000"))
            cell.value = value
            cell.fill  = PatternFill(fill_type="solid", fgColor=bg)
            cell.font  = Font(name=_FONT, size=10, bold=True, color=fg)
            cell.alignment = Alignment(horizontal="center", vertical="center")

        else:
            cell.value = value
            cell.font  = data_font

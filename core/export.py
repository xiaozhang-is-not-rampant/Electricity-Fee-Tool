# -*- coding: utf-8 -*-
"""导出记录为 Excel（版式对齐原「电费」sheet）。"""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from core.calculator import Record

HEADERS = [
    "时间", "楼层", "电表数额", "充值前剩余数额（元）", "物业报剩余电量（度）",
    "公共区域耗电量", "每户剩余总电量（度）", "充值数额（元）", "剩余总电费（元）",
    "剩余电费额（元）", "充值后剩余电量（度）",
]
MERGED_COLS = (1, 5, 6, 9, 11)  # A/E/F/I/K 记录级字段，双户时合并


def export_records(records: list[Record], path: str | Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "电费"
    center = Alignment(horizontal="center", vertical="center")

    ws.append(HEADERS)
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = center

    row = 2
    for r in records:
        n = len(r.units)
        for i, u in enumerate(r.units):
            rr = row + i
            ws.cell(rr, 1, r.date)
            ws.cell(rr, 2, u.unit)
            ws.cell(rr, 3, u.meter_value)
            ws.cell(rr, 4, u.balance_before_fee)
            ws.cell(rr, 5, r.property_kwh)
            ws.cell(rr, 6, r.common_kwh)
            ws.cell(rr, 7, u.balance_before_kwh)
            ws.cell(rr, 8, u.topup)
            ws.cell(rr, 9, r.total_fee)
            ws.cell(rr, 10, u.balance_after_fee)
            ws.cell(rr, 11, u.balance_after_kwh)
        if n > 1:
            for col in MERGED_COLS:
                ws.merge_cells(
                    start_row=row, start_column=col, end_row=row + n - 1, end_column=col
                )
        for col in MERGED_COLS:
            ws.cell(row, col).alignment = center
        row += n

    for row_cells in ws.iter_rows(min_row=2):
        for c in row_cells:
            if isinstance(c.value, float):
                c.number_format = "0.00"

    widths = [12, 10, 10, 18, 18, 14, 16, 12, 14, 14, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    wb.save(path)
    return Path(path)
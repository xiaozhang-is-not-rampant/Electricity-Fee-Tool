# -*- coding: utf-8 -*-
"""导出 Excel 测试。"""

from __future__ import annotations

from openpyxl import load_workbook

from core.export import export_records


def test_export_roundtrip(tmp_path, chain):
    path = tmp_path / "out.xlsx"
    export_records(chain, path)
    assert path.exists()

    wb = load_workbook(path)
    ws = wb["电费"]
    # 1 行表头 + 11 条记录 × 2 户
    assert ws.max_row == 1 + 22
    assert ws.cell(1, 1).value == "时间"
    # 第一条记录（2025-11-28）占第 2-3 行
    assert ws.cell(2, 1).value == "2025-11-28"
    # 第二条记录（2025-12-02）占第 4-5 行，上户行
    assert ws.cell(4, 1).value == "2025-12-02"
    assert ws.cell(4, 3).value == 5693.14
    assert abs(ws.cell(4, 7).value - 265.87) < 1e-6
    assert abs(ws.cell(4, 10).value - 212.696) < 1e-6
    # 合并单元格：公共列 A/E/F/I/K 跨两行
    merged = {str(rng) for rng in ws.merged_cells.ranges}
    assert "A2:A3" in merged
    assert "A4:A5" in merged
    assert "I4:I5" in merged
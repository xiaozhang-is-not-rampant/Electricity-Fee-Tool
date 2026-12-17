# -*- coding: utf-8 -*-
"""测试公共数据：Excel「电费」sheet 的真实记录（含初始行）。

断言基准为 Excel 中既有计算结果的显示值。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.calculator import Record, UnitRow, compute_chain  # noqa: E402

UP = "上（中间）"
DOWN = "下（右边）"
PRICE = 0.8

# (日期, 物业报电量E, [(户名, 电表读数, 充值)], 初始行余额G)
ROWS = [
    ("2025-11-28", 153.75, [(UP, 5686.9, 0), (DOWN, 5419.6, 0)], {UP: 272.5, DOWN: -118.75}),
    ("2025-12-02", 125.18, [(UP, 5693.14, 0), (DOWN, 5441.15, 200)], None),
    ("2025-12-23", 179.0, [(UP, 5729.51, 0), (DOWN, 5597.22, 300)], None),
    ("2026-01-27", 146.0, [(UP, 5809.91, 50), (DOWN, 5915.67, 250)], None),
    ("2026-03-10", 148.54, [(UP, 5905.49, 100), (DOWN, 6174.26, 200)], None),
    ("2026-05-05", 170.0, [(UP, 6013.0, 0), (DOWN, 6412.61, 200)], None),
    ("2026-05-31", 248.89, [(UP, 6062.0, 0), (DOWN, 6528.04, 0)], None),
    ("2026-06-12", 168.0, [(UP, 6069.74, 100), (DOWN, 6598.59, 200)], None),
    ("2026-07-21", 152.0, [(UP, 6202.44, 100), (DOWN, 6847.56, 200)], None),
    ("2026-08-21", 192.0, [(UP, 6311.88, 0), (DOWN, 7065.57, 200)], None),
    ("2026-09-09", 183.0, [(UP, 6435.4, 200), (DOWN, 7198.18, 100)], None),
]


def build_records() -> list[Record]:
    """组装 11 条记录（未经计算）。"""
    records: list[Record] = []
    for date, e, units, initial in ROWS:
        rec = Record(date=date, property_kwh=e, price=PRICE)
        for unit, meter, topup in units:
            rec.units.append(UnitRow(unit=unit, meter_value=meter, topup=topup))
        if initial:
            for u in rec.units:
                u.balance_before_kwh = initial[u.unit]
        records.append(rec)
    return records


@pytest.fixture
def chain() -> list[Record]:
    """计算完成的 11 条记录链。"""
    return compute_chain(build_records())
# -*- coding: utf-8 -*-
"""桥接层测试：预计剩余天数按每户历史各期的加权日均用电估算。"""

from __future__ import annotations

import pytest

from core.calculator import Record, UnitRow, compute_chain
from core.db import Database
from tests.conftest import DOWN, UP, build_records
from web.bridge import Api, _daily_usage


def _rec(date: str, up_delta: float | None, down_delta: float | None) -> Record:
    r = Record(date=date, property_kwh=0, price=0.8)
    r.units = [
        UnitRow(unit=UP, delta_kwh=up_delta),
        UnitRow(unit=DOWN, delta_kwh=down_delta),
    ]
    return r


def test_daily_usage_weights_recent_periods_higher():
    records = [
        _rec("2026-01-01", None, None),   # 初始记录不参与
        _rec("2026-01-11", 100.0, None),  # 日均 10
        _rec("2026-01-21", 50.0, None),   # 日均 5
        _rec("2026-01-31", 60.0, None),   # 日均 6
    ]
    # 权重 1、2、3：(10*1 + 5*2 + 6*3) / 6
    assert _daily_usage(records, UP) == pytest.approx(38 / 6)
    # 该户没有任何差值数据 → 无法估算
    assert _daily_usage(records, DOWN) is None


def test_daily_usage_skips_invalid_periods():
    records = [
        _rec("2026-01-01", None, None),
        _rec("2026-01-11", -5.0, 0.0),    # 负差值跳过；0 度也是有效周期
        _rec("2026-01-21", 30.0, 0.0),    # 日均 3
    ]
    assert _daily_usage(records, UP) == pytest.approx(3.0)  # 仅第二期有效，权重 2
    assert _daily_usage(records, DOWN) is None  # 全程未用电，无法估算
    assert _daily_usage(records[:1], UP) is None  # 只有初始记录


def test_dashboard_days_left_by_history_daily(tmp_path):
    db = Database(tmp_path / "t.db")
    try:
        db.replace_all(compute_chain(build_records()))
        dash = Api(db).get_dashboard()
        records = db.list_records()
        for unit in (UP, DOWN):
            stat = dash["unit_stats"][unit]
            daily = _daily_usage(records, unit)
            assert stat["daily_kwh"] == pytest.approx(daily, abs=0.01)
            assert stat["days_left"] == int(stat["kwh"] / daily)
    finally:
        db.close()

# -*- coding: utf-8 -*-
"""计算内核测试：断言值取自 Excel「电费」sheet 的真实计算结果。"""

from __future__ import annotations

import pytest

from core.calculator import (
    CalcError,
    Record,
    UnitRow,
    compute_record,
    validate,
)
from tests.conftest import DOWN, UP


def test_initial_row(chain):
    r0 = chain[0]
    assert r0.is_initial
    up, down = r0.units
    assert up.balance_before_kwh == pytest.approx(272.5)
    assert up.balance_before_fee == pytest.approx(218.0)
    assert down.balance_before_fee == pytest.approx(-95.0)
    assert r0.total_after_kwh == pytest.approx(153.75)
    assert r0.total_fee == pytest.approx(123.0)
    assert r0.common_kwh is None


def test_second_row_matches_excel(chain):
    """2025-12-02 行：Excel F6=0.78, G=265.87/-140.69, J=212.696/87.448。"""
    r = chain[1]
    assert r.common_kwh == pytest.approx(0.78, abs=1e-6)
    assert r.total_after_kwh == pytest.approx(375.18, abs=1e-6)
    assert r.total_fee == pytest.approx(300.144, abs=1e-6)
    up, down = r.units
    assert up.delta_kwh == pytest.approx(6.24, abs=1e-6)
    assert up.balance_before_kwh == pytest.approx(265.87, abs=1e-6)
    assert up.balance_before_fee == pytest.approx(212.696, abs=1e-6)
    assert down.delta_kwh == pytest.approx(21.55, abs=1e-6)
    assert down.balance_before_kwh == pytest.approx(-140.69, abs=1e-6)
    assert down.balance_after_fee == pytest.approx(87.448, abs=1e-6)


def test_middle_rows_match_excel(chain):
    """2026-05-05: F=7.68；2026-06-12: K=543。"""
    assert chain[5].common_kwh == pytest.approx(7.68, abs=1e-6)
    assert chain[7].total_after_kwh == pytest.approx(543.0, abs=1e-6)


def test_last_row_matches_excel(chain):
    """2026-09-09 行：F=2.87, G=-72.835/255.835, J=141.732/304.668, K=558。"""
    last = chain[-1]
    assert last.common_kwh == pytest.approx(2.87, abs=1e-6)
    assert last.total_after_kwh == pytest.approx(558.0, abs=1e-6)
    assert last.total_fee == pytest.approx(446.4, abs=1e-6)
    up, down = last.units
    assert up.balance_before_kwh == pytest.approx(-72.835, abs=1e-6)
    assert up.balance_after_fee == pytest.approx(141.732, abs=1e-6)
    assert down.balance_before_kwh == pytest.approx(255.835, abs=1e-6)
    assert down.balance_after_fee == pytest.approx(304.668, abs=1e-6)


def test_boundary_precision_values(chain):
    """浮点边界值（x.xx5）保持在 1e-6 内一致。"""
    assert chain[3].units[0].balance_before_kwh == pytest.approx(142.655, abs=1e-6)
    assert chain[3].units[0].balance_before_fee == pytest.approx(114.124, abs=1e-6)
    assert chain[8].units[1].balance_before_kwh == pytest.approx(111.665, abs=1e-6)


def test_initial_balance_mismatch_raises():
    rec = Record(date="2025-11-28", property_kwh=153.75, price=0.8, is_initial=True)
    rec.units = [
        UnitRow(unit=UP, meter_value=5686.9, balance_before_kwh=272.5),
        UnitRow(unit=DOWN, meter_value=5419.6, balance_before_kwh=0.0),
    ]
    with pytest.raises(CalcError):
        compute_record(rec)


def test_validate_warnings():
    prev_meter = {UP: 100.0, DOWN: 50.0}
    rec = Record(date="2026-01-01", property_kwh=10.0, price=0.8)
    rec.units = [
        UnitRow(unit=UP, meter_value=90.0),   # 读数倒退
        UnitRow(unit=DOWN, meter_value=60.0, topup=-5.0),  # 负充值
    ]
    rec.common_kwh = -2.0  # 公共耗电为负
    warnings = validate(rec, prev_meter)
    assert any("倒退" in w for w in warnings)
    assert any("负数" in w for w in warnings)
    assert any("充值数额为负" in w for w in warnings)
# -*- coding: utf-8 -*-
"""数据层测试。"""

from __future__ import annotations

import pytest

from core.calculator import Record, UnitRow, compute_chain
from core.db import Database
from tests.conftest import DOWN, UP, build_records


def test_settings_defaults(tmp_path):
    db = Database(tmp_path / "t.db")
    try:
        assert db.get_price() == 0.8
        assert db.get_units() == [UP, DOWN]
        db.set_price(0.85)
        assert db.get_price() == 0.85
    finally:
        db.close()


def test_replace_all_roundtrip(tmp_path):
    db = Database(tmp_path / "t.db")
    try:
        db.replace_all(compute_chain(build_records()))
        loaded = db.list_records()
        assert len(loaded) == 11
        assert loaded[0].is_initial
        assert loaded[1].units[0].balance_before_kwh == pytest.approx(265.87, abs=1e-6)
        assert loaded[-1].total_fee == pytest.approx(446.4, abs=1e-6)
        assert loaded[-1].units[1].balance_after_fee == pytest.approx(304.668, abs=1e-6)
    finally:
        db.close()


def test_insert_and_delete_recompute(tmp_path):
    db = Database(tmp_path / "t.db")
    try:
        db.replace_all(compute_chain(build_records()))

        new_rec = Record(date="2026-10-15", property_kwh=200.0, price=0.8)
        new_rec.units = [
            UnitRow(unit=UP, meter_value=6500.0, topup=100.0),
            UnitRow(unit=DOWN, meter_value=7250.0, topup=200.0),
        ]
        db.insert_record(new_rec)

        loaded = db.list_records()
        assert len(loaded) == 12
        last = loaded[-1]
        assert last.id is not None
        assert last.common_kwh is not None
        assert last.units[0].balance_before_kwh is not None

        db.delete_record(last.id)
        assert len(db.list_records()) == 11
    finally:
        db.close()
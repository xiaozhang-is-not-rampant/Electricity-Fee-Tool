# -*- coding: utf-8 -*-
"""UI 冒烟测试（离屏渲染，不弹出窗口）。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.calculator import compute_chain  # noqa: E402
from core.db import Database  # noqa: E402
from tests.conftest import build_records  # noqa: E402


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _seeded_db(tmp_path):
    db = Database(tmp_path / "t.db")
    db.replace_all(compute_chain(build_records()))
    return db


def test_main_window_smoke(app, tmp_path):
    db = _seeded_db(tmp_path)
    from ui.main_window import MainWindow

    win = MainWindow(db)
    win.show()
    assert win.record_page.table.rowCount() == 22  # 11 条记录 × 2 户
    assert win.record_page.cards_layout.count() == 2  # 两张余额卡
    win.close()
    db.close()


def test_record_dialog_empty_and_filled(app, tmp_path):
    db = _seeded_db(tmp_path)
    from PySide6.QtWidgets import QWidget

    from ui.record_dialog import RecordDialog

    parent = QWidget()
    dlg = RecordDialog(db, parent=parent)
    assert "请填写" in dlg.preview.toPlainText()
    assert not dlg.validate()  # 空表单不能保存

    dlg.property_edit.setText("200")
    for unit, inputs in dlg.unit_boxes.items():
        inputs.meter.setText("6600" if unit.startswith("上") else "7300")
        inputs.topup.setText("100")
    text = dlg.preview.toPlainText()
    assert "公共区域耗电" in text
    assert "充值后总剩余电量" in text
    dlg.close()
    db.close()


def test_record_dialog_edit_existing(app, tmp_path):
    db = _seeded_db(tmp_path)
    from PySide6.QtWidgets import QWidget

    from ui.record_dialog import RecordDialog

    parent = QWidget()
    records = db.list_records()
    dlg = RecordDialog(db, record=records[1], parent=parent)  # 编辑 2025-12-02
    text = dlg.preview.toPlainText()
    assert "265.87" in text  # 充值前剩余电量
    assert "87.45" in text    # 下户充值后剩余
    dlg.close()
    db.close()
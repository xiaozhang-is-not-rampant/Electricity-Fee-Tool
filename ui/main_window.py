# -*- coding: utf-8 -*-
"""主窗口（Fluent 风格）：余额看板 + 记录表格 + 图表页。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from qfluentwidgets import (
    Action,
    CaptionLabel,
    CommandBar,
    ElevatedCardWidget,
    FluentIcon,
    FluentWindow,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    StrongBodyLabel,
    TableItemDelegate,
    TableWidget,
    isDarkTheme,
)

from core.calculator import Record
from core.db import Database
from core.export import export_records
from ui.charts_page import ChartsPage
from ui.record_dialog import RecordDialog

COLUMNS = [
    "时间", "户", "电表读数", "本期用电", "充值前电量", "充值前金额",
    "充值", "充值后金额", "物业报电量", "公共耗电", "充值后总电量", "剩余总电费",
]
# 记录级字段所在的列（双户时跨两行合并显示）
MERGED_COLS = (0, 8, 9, 10, 11)


def _fmt(v: float | None) -> str:
    return "" if v is None else f"{v:.2f}"


def _theme_colors() -> tuple[QColor, QColor, QColor]:
    """按当前主题返回 (欠费红, 充值绿, 次要灰)。"""
    if isDarkTheme():
        return QColor("#ff99a4"), QColor("#6ccb5f"), QColor("#9d9d9d")
    return QColor("#d13438"), QColor("#107c10"), QColor("#8a8f98")


class RecordPage(QWidget):
    """电费记录页：余额卡片 + 表格。"""

    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        self.records: list[Record] = []
        self.row_record: dict[int, Record] = {}
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 24, 24, 16)
        root.setSpacing(16)

        self.cards_layout = QHBoxLayout()
        self.cards_layout.setSpacing(16)
        root.addLayout(self.cards_layout)

        self.command_bar = CommandBar()
        self.command_bar.addAction(
            Action(FluentIcon.ADD, "新增记录", triggered=self.add_record)
        )
        self.command_bar.addAction(
            Action(FluentIcon.EDIT, "编辑", triggered=self.edit_record)
        )
        self.command_bar.addAction(
            Action(FluentIcon.DELETE, "删除", triggered=self.delete_record)
        )
        self.command_bar.addSeparator()
        self.command_bar.addAction(
            Action(FluentIcon.SAVE_AS, "导出 Excel", triggered=self.export_excel)
        )
        root.addWidget(self.command_bar)

        self.table = TableWidget()
        self.table.setItemDelegate(TableItemDelegate(self.table))
        self.table.setBorderVisible(True)
        self.table.setBorderRadius(8)
        self.table.setColumnCount(len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.doubleClicked.connect(lambda *_: self.edit_record())
        self.table.horizontalHeader().setStretchLastSection(True)
        root.addWidget(self.table, 1)

    # ------------------------------------------------------------------ 刷新
    def refresh(self, records: list[Record]):
        self.records = records
        self._fill_table()
        self._fill_cards()

    def _fill_table(self):
        self.table.clearSpans()
        self.row_record.clear()
        total_rows = sum(len(r.units) for r in self.records)
        self.table.setRowCount(total_rows)
        red, green, gray = _theme_colors()

        row = 0
        for r in self.records:
            n = len(r.units)
            for i, u in enumerate(r.units):
                rr = row + i
                self.row_record[rr] = r
                values = [
                    r.date, u.unit, _fmt(u.meter_value), _fmt(u.delta_kwh),
                    _fmt(u.balance_before_kwh), _fmt(u.balance_before_fee),
                    _fmt(u.topup), _fmt(u.balance_after_fee),
                    _fmt(r.property_kwh), _fmt(r.common_kwh),
                    _fmt(r.total_after_kwh), _fmt(r.total_fee),
                ]
                for col, text in enumerate(values):
                    item = QTableWidgetItem(text)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.table.setItem(rr, col, item)
                self._paint_row(rr, u, r, red, green, gray)
            if n > 1:
                for col in MERGED_COLS:
                    self.table.setSpan(row, col, n, 1)
            row += n

        self.table.resizeColumnsToContents()

    def _paint_row(self, rr: int, u, r: Record, red: QColor, green: QColor, gray: QColor):
        if r.is_initial:
            for col in range(len(COLUMNS)):
                if col not in (4, 7):  # 余额列保留着色
                    self.table.item(rr, col).setForeground(QBrush(gray))
        if u.balance_after_fee is not None and u.balance_after_fee < 0:
            self.table.item(rr, 7).setForeground(QBrush(red))
        if u.balance_before_kwh is not None and u.balance_before_kwh < 0:
            self.table.item(rr, 4).setForeground(QBrush(red))
        if u.topup:
            item = self.table.item(rr, 6)
            item.setForeground(QBrush(green))
            font = item.font()
            font.setBold(True)
            item.setFont(font)

    def _fill_cards(self):
        while self.cards_layout.count():
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w:
                w.deleteLater()

        last = self.records[-1] if self.records else None
        units = self.db.get_units()
        n_units = len(units)
        red, green, _ = _theme_colors()

        for unit in units:
            card = ElevatedCardWidget()
            v = QVBoxLayout(card)
            v.setContentsMargins(20, 14, 20, 14)
            v.setSpacing(4)
            v.addWidget(StrongBodyLabel(unit))

            cur_fee = cur_kwh = None
            if last:
                for u in last.units:
                    if u.unit == unit:
                        cur_fee, cur_kwh = u.balance_after_fee, u.balance_after_kwh

            fee_color = red.name() if (cur_fee or 0) < 0 else green.name()
            fee_text = _fmt(cur_fee) if cur_fee is not None else "--"

            fee_row = QHBoxLayout()
            fee_row.setSpacing(10)
            fee_label = CaptionLabel(
                f"<span style='font-size:28px; font-weight:bold; color:{fee_color};'>"
                f"{fee_text}</span>"
                f"<span style='font-size:14px; color:{fee_color};'> 元</span>"
            )
            fee_row.addWidget(fee_label, 0, Qt.AlignmentFlag.AlignBottom)
            kwh_label = CaptionLabel(f"剩余电量 {_fmt(cur_kwh)} 度")
            kwh_label.setStyleSheet("color: #8a8f98; font-size: 13px;")
            fee_row.addWidget(kwh_label, 0, Qt.AlignmentFlag.AlignBottom)
            fee_row.addStretch(1)
            v.addLayout(fee_row)

            topup_sum = delta_sum = common_sum = 0.0
            for r in self.records:
                for u in r.units:
                    if u.unit != unit:
                        continue
                    topup_sum += u.topup
                    if u.delta_kwh:
                        delta_sum += u.delta_kwh
                if r.common_kwh is not None:
                    common_sum += r.common_kwh / n_units
            v.addWidget(
                CaptionLabel(
                    f"累计充值 {topup_sum:.2f} 元 ｜ 累计用电 {delta_sum:.2f} 度 ｜ "
                    f"公摊 {common_sum:.2f} 度"
                )
            )
            self.cards_layout.addWidget(card)

    # ------------------------------------------------------------------ 操作
    def _current_record(self) -> Record | None:
        rows = {i.row() for i in self.table.selectedIndexes()}
        if not rows:
            return None
        return self.row_record.get(min(rows))

    def _parent_window(self):
        return self.window()

    def add_record(self):
        dlg = RecordDialog(self.db, parent=self.window())
        if dlg.exec():
            self._parent_window().refresh()
            self._toast("已新增记录")

    def edit_record(self):
        rec = self._current_record()
        if rec is None:
            self._toast("请先在表格中选择一条记录", success=False)
            return
        dlg = RecordDialog(self.db, record=rec, parent=self.window())
        if dlg.exec():
            self._parent_window().refresh()
            self._toast("已更新记录")

    def delete_record(self):
        rec = self._current_record()
        if rec is None:
            self._toast("请先在表格中选择一条记录", success=False)
            return
        if rec.is_initial:
            self._toast("初始记录不能删除", success=False)
            return
        box = MessageBox("删除确认", f"确定删除 {rec.date} 的记录吗？删除后其余记录将自动重算。", self.window())
        if not box.exec():
            return
        self.db.delete_record(rec.id)
        self._parent_window().refresh()
        self._toast("已删除记录")

    def export_excel(self):
        path, _ = QFileDialog.getSaveFileName(
            self.window(), "导出 Excel", "电费记录.xlsx", "Excel 文件 (*.xlsx)"
        )
        if not path:
            return
        export_records(self.records, path)
        box = MessageBox("导出完成", f"已导出到：\n{path}", self.window())
        box.cancelButton.hide()
        box.exec()

    def _toast(self, text: str, success: bool = True):
        make = InfoBar.success if success else InfoBar.warning
        make(
            title="",
            content=text,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP_RIGHT,
            duration=2000,
            parent=self,
        )


class MainWindow(FluentWindow):
    def __init__(self, db: Database, parent=None):
        super().__init__(parent)
        self.db = db
        self.setWindowTitle("电费记录")
        self.resize(1260, 820)

        self.record_page = RecordPage(db, self)
        self.record_page.setObjectName("recordPage")
        self.charts_page = ChartsPage(self)
        self.charts_page.setObjectName("chartsPage")

        self.addSubInterface(self.record_page, FluentIcon.HOME, "电费记录")
        self.addSubInterface(self.charts_page, FluentIcon.PIE_SINGLE, "图表")
        self.navigationInterface.setExpandWidth(180)

        self.refresh()
        self._center_on_screen()

    def _center_on_screen(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            self.move(
                geo.center().x() - self.width() // 2,
                geo.center().y() - self.height() // 2,
            )

    def refresh(self):
        records = self.db.list_records()
        self.record_page.refresh(records)
        self.charts_page.set_records(records)
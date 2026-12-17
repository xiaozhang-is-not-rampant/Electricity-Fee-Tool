# -*- coding: utf-8 -*-
"""新增 / 编辑抄表记录的对话框（Fluent 风格），输入时实时预览计算结果。"""

from __future__ import annotations

from PySide6.QtCore import QDate
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QVBoxLayout

from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    LineEdit,
    MessageBox,
    MessageBoxBase,
    PlainTextEdit,
    SimpleCardWidget,
    StrongBodyLabel,
    SubtitleLabel,
    ZhDatePicker,
)

from core.calculator import CalcError, Record, UnitRow, compute_chain, validate
from core.db import Database

# 新增记录在预览排序时使用的临时 id（保证排在真记录之后）
TEMP_ID = 10**9


def _num_edit(placeholder: str = "", decimals: int = 2) -> LineEdit:
    """允许为空的小数输入框。"""
    le = LineEdit()
    le.setPlaceholderText(placeholder)
    validator = QDoubleValidator(-1e9, 1e9, decimals, le)
    validator.setNotation(QDoubleValidator.Notation.StandardNotation)
    le.setValidator(validator)
    return le


def _text_to_float(le: LineEdit) -> float | None:
    text = le.text().strip()
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _fmt(v: float | None, decimals: int = 2) -> str:
    return "" if v is None else f"{v:.{decimals}f}"


class UnitInputs:
    """一户的三个输入控件。"""

    def __init__(self):
        self.meter = _num_edit("上次读数", 3)
        self.g = _num_edit("初始剩余电量", 3)
        self.topup = _num_edit("未充值留空", 2)


class RecordDialog(MessageBoxBase):
    """record=None 时为新增记录；否则编辑既有记录。"""

    def __init__(self, db: Database, record: Record | None = None, parent=None):
        super().__init__(parent)
        self.db = db
        self.edit_record = record
        self.units = db.get_units()
        self.result_record: Record | None = None

        self.titleLabel = SubtitleLabel("编辑记录" if record else "新增记录")
        self.viewLayout.addWidget(self.titleLabel)
        self.viewLayout.setSpacing(10)
        self.widget.setMinimumWidth(700)

        self._build_body()
        self._load_values()

        self.yesButton.setText("保存")
        self.cancelButton.setText("取消")
        self.accepted.connect(self._do_save)
        self._update_preview()

    # ------------------------------------------------------------------ UI
    def _build_body(self):
        # 日期 + 物业报电量
        top = QHBoxLayout()
        top.setSpacing(16)

        date_col = QVBoxLayout()
        date_col.setSpacing(4)
        date_col.addWidget(CaptionLabel("抄表日期"))
        self.date_picker = ZhDatePicker(self)
        self.date_picker.setDate(QDate.currentDate())
        date_col.addWidget(self.date_picker)
        top.addLayout(date_col, 1)

        prop_col = QVBoxLayout()
        prop_col.setSpacing(4)
        prop_col.addWidget(CaptionLabel("物业报剩余电量（度，两户合计）"))
        self.property_edit = _num_edit("如 152.00", 2)
        prop_col.addWidget(self.property_edit)
        top.addLayout(prop_col, 1)
        self.viewLayout.addLayout(top)

        # 两户输入卡片
        boxes = QHBoxLayout()
        boxes.setSpacing(12)
        self.unit_boxes: dict[str, UnitInputs] = {}
        self.unit_forms: dict[str, QFormLayout] = {}
        for unit in self.units:
            card = SimpleCardWidget()
            v = QVBoxLayout(card)
            v.setContentsMargins(16, 12, 16, 12)
            v.setSpacing(8)
            v.addWidget(StrongBodyLabel(unit))

            form = QFormLayout()
            form.setSpacing(8)
            inputs = UnitInputs()
            form.addRow(CaptionLabel("电表读数（度）"), inputs.meter)
            form.addRow(CaptionLabel("初始剩余电量（度）"), inputs.g)
            form.addRow(CaptionLabel("充值数额（元）"), inputs.topup)
            v.addLayout(form)

            self.unit_boxes[unit] = inputs
            self.unit_forms[unit] = form
            boxes.addWidget(card)
        self.viewLayout.addLayout(boxes)

        # 预览
        self.viewLayout.addWidget(BodyLabel("计算预览"))
        self.preview = PlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFixedHeight(140)
        self.viewLayout.addWidget(self.preview)

        self.warn_label = CaptionLabel()
        self.warn_label.setWordWrap(True)
        self.warn_label.setStyleSheet("color: #d13438;")
        self.viewLayout.addWidget(self.warn_label)

        # 实时预览信号
        self.date_picker.dateChanged.connect(self._update_preview)
        self.property_edit.textChanged.connect(self._update_preview)
        for inputs in self.unit_boxes.values():
            for w in (inputs.meter, inputs.g, inputs.topup):
                w.textChanged.connect(self._update_preview)

    # ------------------------------------------------------------------ 初始值
    def _load_values(self):
        records = self.db.list_records()
        last = records[-1] if records else None

        self.is_initial = (
            bool(self.edit_record.is_initial) if self.edit_record else len(records) == 0
        )
        # 初始行才显示“初始剩余电量”输入
        for form in self.unit_forms.values():
            form.setRowVisible(1, self.is_initial)

        if self.edit_record:
            self.date_picker.setDate(
                QDate.fromString(self.edit_record.date, "yyyy-MM-dd")
            )
            self.property_edit.setText(_fmt(self.edit_record.property_kwh))
            for u in self.edit_record.units:
                inputs = self.unit_boxes.get(u.unit)
                if inputs:
                    inputs.meter.setText(_fmt(u.meter_value, 3))
                    inputs.g.setText(_fmt(u.balance_before_kwh, 3))
                    inputs.topup.setText(_fmt(u.topup) if u.topup else "")
        elif last:
            # 新记录：占位提示上次读数
            prev_meter = {u.unit: u.meter_value for u in last.units}
            for unit, inputs in self.unit_boxes.items():
                m = prev_meter.get(unit)
                if m is not None:
                    inputs.meter.setPlaceholderText(f"上次 {m:g}")

    # ------------------------------------------------------------------ 计算
    def _build_record(self) -> Record | None:
        """从输入控件构造 Record；缺必填项时返回 None。"""
        e = _text_to_float(self.property_edit)
        if e is None:
            return None
        rec = Record(
            date=self.date_picker.getDate().toString("yyyy-MM-dd"),
            property_kwh=e,
            price=self.db.get_price(),
            is_initial=self.is_initial,
            note=self.edit_record.note if self.edit_record else "",
            id=self.edit_record.id if self.edit_record else None,
        )
        for unit in self.units:
            inputs = self.unit_boxes[unit]
            meter = _text_to_float(inputs.meter)
            if meter is None:
                return None
            u = UnitRow(unit=unit, meter_value=meter, topup=_text_to_float(inputs.topup) or 0.0)
            if self.is_initial:
                g = _text_to_float(inputs.g)
                if g is None:
                    return None
                u.balance_before_kwh = g
            rec.units.append(u)
        return rec

    def _computed(self) -> tuple[Record | None, list[str], list[Record]]:
        """返回 (计算后的记录, 警告列表, 全链)；无法计算时记录为 None。"""
        new_rec = self._build_record()
        if new_rec is None:
            tip = "请填写：物业报剩余电量、各户电表读数"
            if self.is_initial:
                tip += "、各户初始剩余电量"
            return None, [tip], []

        records = self.db.list_records()
        if self.edit_record is not None:
            records = [new_rec if r.id == self.edit_record.id else r for r in records]
        else:
            new_rec.id = TEMP_ID
            records.append(new_rec)
        records.sort(key=lambda r: (r.date, r.id or 0))
        try:
            compute_chain(records)
        except CalcError as exc:
            return None, [f"无法计算：{exc}"], records

        idx = next(i for i, r in enumerate(records) if r is new_rec)
        prev_meter = None
        if idx > 0:
            prev_meter = {
                u.unit: u.meter_value
                for u in records[idx - 1].units
                if u.meter_value is not None
            }
        warnings = validate(new_rec, prev_meter)
        if not new_rec.is_initial:
            for u in new_rec.units:
                if u.delta_kwh is not None and abs(u.delta_kwh) < 1e-9:
                    warnings.append(f"{u.unit} 本期用电为 0，请确认电表读数是否填对")
        return new_rec, warnings, records

    def _update_preview(self, *_):
        rec, warnings, _ = self._computed()
        if rec is None:
            self.preview.setPlainText(warnings[0])
            self.warn_label.clear()
            return

        lines: list[str] = []
        if rec.is_initial:
            lines.append("【初始记录】直接填入各户初始剩余电量，合计须等于物业报电量")
        else:
            lines.append(f"公共区域耗电 F = {rec.common_kwh:.2f} 度（两户均摊）")
        for u in rec.units:
            if rec.is_initial:
                lines.append(
                    f"{u.unit}: 初始剩余 {u.balance_before_kwh:.2f} 度 ≈ "
                    f"{u.balance_before_fee:.2f} 元 | 充值 {u.topup:g} 元 | "
                    f"充值后剩余 {u.balance_after_fee:.2f} 元"
                )
            else:
                lines.append(
                    f"{u.unit}: 本期用电 {u.delta_kwh:.2f} 度 | "
                    f"充值前剩余 {u.balance_before_kwh:.2f} 度 ≈ "
                    f"{u.balance_before_fee:.2f} 元 | 充值 {u.topup:g} 元 | "
                    f"充值后剩余 {u.balance_after_fee:.2f} 元"
                )
        lines.append(
            f"充值后总剩余电量 K = {rec.total_after_kwh:.2f} 度 ｜ "
            f"剩余总电费 I = {rec.total_fee:.2f} 元"
        )
        self.preview.setPlainText("\n".join(lines))
        self.warn_label.setText("；".join(warnings) if warnings else "")

    # ------------------------------------------------------------------ 保存
    def validate(self) -> bool:
        """点击“保存”时先校验；通过后由 accepted 信号落库。"""
        rec, warnings, _ = self._computed()
        if rec is None:
            self.warn_label.setText(warnings[0])
            return False
        if warnings:
            box = MessageBox(
                "确认保存",
                "存在以下提示：\n\n- " + "\n- ".join(warnings) + "\n\n仍要保存吗？",
                self,
            )
            if not box.exec():
                return False
        self.result_record = rec
        return True

    def _do_save(self):
        rec = self.result_record
        if rec is None:
            return
        if self.edit_record is not None:
            self.db.update_record(rec)
        else:
            self.db.insert_record(rec)
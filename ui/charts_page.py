# -*- coding: utf-8 -*-
"""图表页：各户余额趋势 + 每期用电量（置于白色圆角卡片内）。"""

from __future__ import annotations

import math

from PySide6.QtCharts import (
    QBarCategoryAxis,
    QBarSeries,
    QBarSet,
    QChart,
    QChartView,
    QDateTimeAxis,
    QLineSeries,
    QValueAxis,
)
from PySide6.QtCore import QDateTime, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from core.calculator import Record

LINE_COLORS = ["#2e86de", "#e67e22", "#8e44ad", "#16a085"]
BAR_COLORS = ["#2e86de", "#e67e22", "#95a5a6"]


def _wrap_in_card(view: QChartView) -> QFrame:
    """把图表放进白色圆角卡片，突出内容层级。"""
    frame = QFrame()
    frame.setObjectName("chartFrame")
    frame.setStyleSheet(
        "#chartFrame { background: #ffffff; border: 1px solid #e5e7eb; "
        "border-radius: 10px; }"
    )
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(6, 6, 6, 6)
    layout.addWidget(view)
    return frame


class ChartsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.balance_view = QChartView()
        self.usage_view = QChartView()
        for view in (self.balance_view, self.usage_view):
            view.setRenderHint(QPainter.RenderHint.Antialiasing)
            view.setStyleSheet("background: transparent;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 16)
        layout.setSpacing(16)
        layout.addWidget(_wrap_in_card(self.balance_view), 1)
        layout.addWidget(_wrap_in_card(self.usage_view), 1)

    def set_records(self, records: list[Record]):
        self._build_balance_chart(records)
        self._build_usage_chart(records)

    # ------------------------------------------------------------------ 余额趋势
    def _build_balance_chart(self, records: list[Record]):
        chart = QChart()
        chart.setTitle("各户余额趋势（充值后剩余电费，元）")
        chart.setBackgroundVisible(False)
        chart.legend().setVisible(True)
        chart.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)

        unit_names = [u.unit for u in records[0].units] if records else []
        all_values: list[float] = []
        for i, name in enumerate(unit_names):
            series = QLineSeries()
            series.setName(name)
            pen = series.pen()
            pen.setWidth(3)
            pen.setColor(QColor(LINE_COLORS[i % len(LINE_COLORS)]))
            series.setPen(pen)
            for r in records:
                for u in r.units:
                    if u.unit == name and u.balance_after_fee is not None:
                        dt = QDateTime.fromString(r.date, "yyyy-MM-dd")
                        series.append(dt.toMSecsSinceEpoch(), u.balance_after_fee)
                        all_values.append(u.balance_after_fee)
            chart.addSeries(series)

        axis_x = QDateTimeAxis()
        axis_x.setFormat("yyyy-MM")
        axis_x.setTitleText("日期")
        axis_x.setTickCount(min(len(records), 8))
        chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)

        axis_y = QValueAxis()
        axis_y.setTitleText("剩余电费（元）")
        if all_values:
            # 手动取范围，确保覆盖所有曲线的极值（两条曲线负值/峰值不同）
            lo, hi = min(all_values), max(all_values)
            pad = max((hi - lo) * 0.08, 10.0)
            axis_y.setRange(math.floor(lo - pad), math.ceil(hi + pad))
        chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)

        for s in chart.series():
            s.attachAxis(axis_x)
            s.attachAxis(axis_y)
        self.balance_view.setChart(chart)

    # ------------------------------------------------------------------ 每期用电量
    def _build_usage_chart(self, records: list[Record]):
        rows = records[1:] if len(records) > 1 else []  # 初始行没有用电数据
        chart = QChart()
        chart.setTitle("每期用电量（度）")
        chart.setBackgroundVisible(False)
        chart.legend().setVisible(True)
        chart.setAnimationOptions(QChart.AnimationOption.SeriesAnimations)

        series = QBarSeries()
        unit_names = [u.unit for u in rows[0].units] if rows else []
        for i, name in enumerate(unit_names):
            bar = QBarSet(name)
            bar.setColor(QColor(BAR_COLORS[i % len(BAR_COLORS)]))
            for r in rows:
                for u in r.units:
                    if u.unit == name:
                        bar.append(u.delta_kwh or 0.0)
            series.append(bar)

        common = QBarSet("公共区域")
        common.setColor(QColor(BAR_COLORS[2]))
        for r in rows:
            common.append(r.common_kwh or 0.0)
        series.append(common)
        chart.addSeries(series)

        axis_x = QBarCategoryAxis()
        axis_x.append([r.date for r in rows])
        axis_x.setLabelsAngle(-40)
        chart.addAxis(axis_x, Qt.AlignmentFlag.AlignBottom)

        axis_y = QValueAxis()
        axis_y.setTitleText("电量（度）")
        chart.addAxis(axis_y, Qt.AlignmentFlag.AlignLeft)

        series.attachAxis(axis_x)
        series.attachAxis(axis_y)
        self.usage_view.setChart(chart)
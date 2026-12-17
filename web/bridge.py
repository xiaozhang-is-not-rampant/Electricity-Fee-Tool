# -*- coding: utf-8 -*-
"""pywebview JS <-> Python 桥接层。

前端通过 pywebview.api.<method>(payload) 调用这里的公开方法，
统一返回 {"ok": bool, ...} 结构。
"""

from __future__ import annotations

from datetime import date as _date

from core.calculator import CalcError, Record, UnitRow, compute_chain, validate
from core.db import Database
from core.export import export_records


def record_to_dict(r: Record) -> dict:
    return {
        "id": r.id,
        "date": r.date,
        "is_initial": r.is_initial,
        "property_kwh": r.property_kwh,
        "price": r.price,
        "common_kwh": r.common_kwh,
        "total_after_kwh": r.total_after_kwh,
        "total_fee": r.total_fee,
        "note": r.note,
        "units": [
            {
                "unit": u.unit,
                "meter_value": u.meter_value,
                "topup": u.topup,
                "delta_kwh": u.delta_kwh,
                "balance_before_kwh": u.balance_before_kwh,
                "balance_after_kwh": u.balance_after_kwh,
                "balance_before_fee": u.balance_before_fee,
                "balance_after_fee": u.balance_after_fee,
            }
            for u in r.units
        ],
    }


def _daily_usage(records: list[Record], unit: str) -> float | None:
    """该户历史各期日均用电量（越近的周期权重越高）。

    每期日均 = 本期电表差值 / 与上一期的间隔天数；初始记录与负差值跳过。
    权重按周期先后取 1..N 线性递增，兼顾长期水平与近期变化。
    返回 None 表示没有可用的历史周期或期间完全未用电。
    """
    weighted = total_weight = 0.0
    for i in range(1, len(records)):
        u = next((x for x in records[i].units if x.unit == unit), None)
        if u is None or u.delta_kwh is None or u.delta_kwh < 0:
            continue
        span = max(
            (
                _date.fromisoformat(records[i].date)
                - _date.fromisoformat(records[i - 1].date)
            ).days,
            1,
        )
        weighted += i * (u.delta_kwh / span)
        total_weight += i
    if total_weight <= 0 or weighted <= 0:
        return None
    return weighted / total_weight


def _build_record(payload: dict, default_price: float) -> Record:
    units = [
        UnitRow(
            unit=str(u["unit"]),
            meter_value=None if u.get("meter_value") in (None, "") else float(u["meter_value"]),
            topup=float(u.get("topup") or 0),
            balance_before_kwh=(
                None if u.get("balance_before_kwh") in (None, "")
                else float(u["balance_before_kwh"])
            ),
        )
        for u in payload["units"]
    ]
    return Record(
        id=payload.get("id"),
        date=str(payload["date"]),
        is_initial=bool(payload.get("is_initial")),
        property_kwh=float(payload["property_kwh"]),
        price=float(payload.get("price") or default_price),
        units=units,
        note=str(payload.get("note") or ""),
    )


class Api:
    def __init__(self, db: Database):
        # 注意：属性必须以下划线开头，pywebview 会跳过私有属性枚举；
        # 公开属性会被 get_functions 递归遍历，指向 Window/数据库连接时会卡死。
        self._db = db
        self._window = None  # 由 main.py 注入（导出对话框用）

    # ------------------------------------------------------------------ 读取
    def get_settings(self) -> dict:
        return {
            "ok": True,
            "units": self._db.get_units(),
            "price": self._db.get_price(),
            "db_path": str(self._db.path),
        }

    def get_records(self) -> dict:
        records = self._db.list_records()
        return {"ok": True, "records": [record_to_dict(r) for r in records]}

    def get_dashboard(self) -> dict:
        records = self._db.list_records()
        units = self._db.get_units()
        if not records:
            return {"ok": True, "empty": True, "units": units}
        n = len(units)
        last = records[-1]

        unit_stats = {}
        for unit in units:
            topup_sum = delta_sum = common_sum = 0.0
            for r in records:
                for u in r.units:
                    if u.unit != unit:
                        continue
                    topup_sum += u.topup
                    if u.delta_kwh:
                        delta_sum += u.delta_kwh
                if r.common_kwh is not None:
                    common_sum += r.common_kwh / n
            cur = next((u for u in last.units if u.unit == unit), None)
            # 预计剩余天数：该户余额 / 历史各期综合日均用电
            daily = _daily_usage(records, unit)
            days_left = None
            if daily and cur and cur.balance_after_kwh is not None and cur.balance_after_kwh > 0:
                days_left = int(cur.balance_after_kwh / daily)
            unit_stats[unit] = {
                "fee": cur.balance_after_fee if cur else None,
                "kwh": cur.balance_after_kwh if cur else None,
                "topup_sum": round(topup_sum, 2),
                "delta_sum": round(delta_sum, 2),
                "common_sum": round(common_sum, 2),
                "daily_kwh": round(daily, 2) if daily else None,
                "days_left": days_left,
            }

        total_fee = sum(v["fee"] or 0 for v in unit_stats.values())
        total_delta = sum(v["delta_sum"] for v in unit_stats.values())
        span_days = max(
            (_date.fromisoformat(last.date) - _date.fromisoformat(records[0].date)).days, 1
        )
        return {
            "ok": True,
            "empty": False,
            "units": units,
            "last_date": last.date,
            "record_count": len(records),
            "unit_stats": unit_stats,
            "total_fee": round(total_fee, 2),
            "monthly_use": round(total_delta / (span_days / 30.44), 1),
            "last_property_kwh": last.property_kwh,
            "last_common_kwh": last.common_kwh,
            "trend": [
                [r.date, [next(u for u in r.units if u.unit == un).balance_after_fee for un in units]]
                for r in records
            ],
        }

    # ------------------------------------------------------------------ 预演
    def _rehearse(self, payload: dict) -> tuple[Record | None, list[str], str | None]:
        """在内存中预演插入/更新后的记录链，返回 (目标记录, 警告, 错误)。"""
        try:
            candidate = _build_record(payload, self._db.get_price())
        except (KeyError, TypeError, ValueError) as exc:
            return None, [], f"数据不完整：{exc}"

        records = self._db.list_records()
        if candidate.id is not None:
            existing = next((r for r in records if r.id == candidate.id), None)
            if existing is None:
                return None, [], "要编辑的记录不存在（可能已被删除）"
            candidate.is_initial = existing.is_initial  # 初始标记不允许修改
            records = [r for r in records if r.id != candidate.id]

        merged = records + [candidate]
        merged.sort(key=lambda r: (r.date, r.id if r.id is not None else 10**9))
        try:
            compute_chain(merged)
        except CalcError as exc:
            return None, [], str(exc)

        idx = merged.index(candidate)
        prev_meter = None
        if idx > 0:
            prev = merged[idx - 1]
            prev_meter = {u.unit: u.meter_value for u in prev.units if u.meter_value is not None}
        warnings = validate(candidate, prev_meter)
        return candidate, warnings, None

    def preview_record(self, payload: dict) -> dict:
        candidate, warnings, error = self._rehearse(payload)
        if error:
            return {"ok": False, "error": error}
        return {"ok": True, "preview": record_to_dict(candidate), "warnings": warnings}

    # ------------------------------------------------------------------ 写入
    def save_record(self, payload: dict) -> dict:
        candidate, warnings, error = self._rehearse(payload)
        if error:
            return {"ok": False, "error": error}
        if payload.get("id"):
            self._db.update_record(candidate)
        else:
            self._db.insert_record(candidate)
        return {
            "ok": True,
            "warnings": warnings,
            "records": [record_to_dict(r) for r in self._db.list_records()],
        }

    def delete_record(self, record_id: int) -> dict:
        records = self._db.list_records()
        target = next((r for r in records if r.id == record_id), None)
        if target is None:
            return {"ok": False, "error": "记录不存在"}
        if records and records[0].id == record_id:
            return {"ok": False, "error": "初始记录不能删除"}
        self._db.delete_record(int(record_id))
        return {
            "ok": True,
            "records": [record_to_dict(r) for r in self._db.list_records()],
        }

    def set_settings(self, payload: dict) -> dict:
        units = payload.get("units")
        if units:
            units = [str(u).strip() for u in units]
            if any(not u for u in units):
                return {"ok": False, "error": "户名不能为空"}
            if len(set(units)) != len(units):
                return {"ok": False, "error": "户名不能重复"}
            old_units = self._db.get_units()
            if len(units) == len(old_units):
                for old, new in zip(old_units, units):
                    if old != new:
                        self._db.conn.execute(
                            "UPDATE readings SET unit = ? WHERE unit = ?", (new, old)
                        )
                self._db.conn.commit()
            self._db.set_units(units)

        price = payload.get("price")
        if price is not None:
            try:
                price = float(price)
            except (TypeError, ValueError):
                return {"ok": False, "error": "单价必须是数字"}
            if price <= 0:
                return {"ok": False, "error": "单价必须大于 0"}
            self._db.set_price(price)

        return {"ok": True, **{k: v for k, v in self.get_settings().items() if k != "ok"}}

    # ------------------------------------------------------------------ 导出
    def export_excel(self) -> dict:
        if self._window is None:
            return {"ok": False, "error": "窗口未就绪"}
        import webview

        result = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename="电费记录.xlsx",
            file_types=("Excel 文件 (*.xlsx)",),
        )
        if not result:
            return {"ok": True, "cancelled": True}
        path = result if isinstance(result, str) else result[0]
        if not str(path).lower().endswith(".xlsx"):
            path = f"{path}.xlsx"
        export_records(self._db.list_records(), path)
        return {"ok": True, "path": str(path)}
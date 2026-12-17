# -*- coding: utf-8 -*-
"""电费分摊计算内核（与 Excel「电费」sheet 的计算逻辑一致）。

每次抄表录入（手动字段）:
    记录级: 时间 date、物业报剩余电量 property_kwh(E)、单价 price
    每户级: 电表读数 meter_value(C)、充值数额 topup(H)

派生字段（按 Excel 的自动计算顺序 F -> D -> G -> I -> J -> K）:
    common_kwh         F 公共区域耗电量 = 上次充值后总电量 - 本次物业报电量 - ΣΔC
    balance_before_fee D 充值前剩余数额 = G * p
    balance_before_kwh G 每户充值前剩余电量 = 上次充值后每户电量 - ΔC - F/n
    total_fee          I 剩余总电费 = K * p
    balance_after_fee  J 每户充值后剩余电费额 = D + H
    total_after_kwh    K 充值后总剩余电量 = E + ΣH / p

初始记录（is_initial=True）: 直接给出每户初始剩余电量 G（合计须等于 E），
不计算公共耗电。
"""

from __future__ import annotations

from dataclasses import dataclass, field

# 金额/电量在业务上均为两位小数，浮点比较以此为准
EPS = 1e-6


class CalcError(ValueError):
    """数据不满足计算前提。"""


@dataclass(eq=False)
class UnitRow:
    """一条记录中某一户的数据。"""

    unit: str                          # 户名，如 "上（中间）"
    meter_value: float | None = None   # C 电表读数（累计度数）
    topup: float = 0.0                 # H 充值数额（元）

    # ---- 派生字段 ----
    delta_kwh: float | None = None          # ΔC 本期电表差值
    balance_before_kwh: float | None = None  # G 充值前剩余电量
    balance_after_kwh: float | None = None   # 充值后剩余电量（G + H/p）
    balance_before_fee: float | None = None  # D 充值前剩余数额（元）
    balance_after_fee: float | None = None   # J 充值后剩余电费额（元）


@dataclass(eq=False)
class Record:
    """一次抄表记录。"""

    date: str                          # ISO 日期 YYYY-MM-DD
    property_kwh: float                # E 物业报剩余电量（两户合计）
    price: float                       # 电价快照（元/度）
    units: list[UnitRow] = field(default_factory=list)
    is_initial: bool = False
    note: str = ""
    id: int | None = None

    # ---- 派生字段 ----
    common_kwh: float | None = None        # F 公共区域耗电量
    total_after_kwh: float | None = None   # K 充值后总剩余电量
    total_fee: float | None = None         # I 剩余总电费


def _require(value, name):
    if value is None:
        raise CalcError(f"缺少必要数据：{name}")
    return value


def compute_record(
    record: Record,
    prev_balance_after: dict[str, float] | None = None,
    prev_meter: dict[str, float] | None = None,
    prev_total_after: float | None = None,
) -> Record:
    """计算一条记录的全部派生字段（原地更新并返回）。

    普通记录的 prev_* 为上一条记录的状态；初始记录不需要 prev_*。
    """
    if not record.units:
        raise CalcError("记录缺少户数据")
    n = len(record.units)
    price = record.price

    if record.is_initial:
        total_g = 0.0
        for u in record.units:
            g = _require(u.balance_before_kwh, f"{u.unit} 初始剩余电量")
            u.delta_kwh = None
            u.balance_before_fee = g * price
            u.balance_after_fee = u.balance_before_fee + u.topup
            u.balance_after_kwh = g + u.topup / price
            total_g += g
        if abs(total_g - record.property_kwh) > EPS:
            raise CalcError(
                f"初始行各户剩余电量合计 {total_g:.3f} 与物业报电量 "
                f"{record.property_kwh:.3f} 不一致"
            )
        record.common_kwh = None
    else:
        if prev_balance_after is None or prev_meter is None or prev_total_after is None:
            raise CalcError("缺少上一条记录的数据，无法计算")
        deltas: dict[str, float] = {}
        for u in record.units:
            c = _require(u.meter_value, f"{u.unit} 电表读数")
            c_prev = _require(prev_meter.get(u.unit), f"{u.unit} 上次电表读数")
            deltas[u.unit] = c - c_prev

        record.common_kwh = prev_total_after - record.property_kwh - sum(deltas.values())
        share = record.common_kwh / n
        for u in record.units:
            g_prev = _require(prev_balance_after.get(u.unit), f"{u.unit} 上次充值后电量")
            u.delta_kwh = deltas[u.unit]
            u.balance_before_kwh = g_prev - deltas[u.unit] - share
            u.balance_before_fee = u.balance_before_kwh * price
            u.balance_after_fee = u.balance_before_fee + u.topup
            u.balance_after_kwh = u.balance_before_kwh + u.topup / price

    total_topup = sum(u.topup for u in record.units)
    record.total_after_kwh = record.property_kwh + total_topup / price
    record.total_fee = record.total_after_kwh * price
    return record


def compute_chain(records: list[Record]) -> list[Record]:
    """按时间顺序重算整条记录链；第一条按初始记录处理。

    用于导入以及修改历史记录后的全量重算。
    """
    prev_balance_after: dict[str, float] | None = None
    prev_meter: dict[str, float] | None = None
    prev_total_after: float | None = None

    for i, r in enumerate(records):
        if i == 0:
            r.is_initial = True
        compute_record(r, prev_balance_after, prev_meter, prev_total_after)
        prev_balance_after = {u.unit: u.balance_after_kwh for u in r.units}
        prev_meter = {u.unit: u.meter_value for u in r.units if u.meter_value is not None}
        prev_total_after = r.total_after_kwh
    return records


def validate(record: Record, prev_meter: dict[str, float] | None = None) -> list[str]:
    """返回数据校验警告列表（不阻断保存）。"""
    warnings: list[str] = []
    if prev_meter:
        for u in record.units:
            if u.meter_value is not None and u.unit in prev_meter:
                if u.meter_value < prev_meter[u.unit] - EPS:
                    warnings.append(
                        f"{u.unit} 电表读数 {u.meter_value} 小于上次 "
                        f"{prev_meter[u.unit]}，读数不应倒退"
                    )
    if not record.is_initial and record.common_kwh is not None and record.common_kwh < -EPS:
        warnings.append(
            f"公共区域耗电计算为负数（{record.common_kwh:.2f} 度），"
            "请检查物业报数或电表读数是否有误"
        )
    for u in record.units:
        if u.topup < 0:
            warnings.append(f"{u.unit} 充值数额为负（{u.topup}）")
    return warnings
# -*- coding: utf-8 -*-
"""从 Excel「电费」sheet 导入历史数据，并逐条与 Excel 计算结果对账。

用法:
    uv run python tools/import_xlsx.py                 # 对账并导入空数据库
    uv run python tools/import_xlsx.py --dry-run       # 只对账，不写库
    uv run python tools/import_xlsx.py --force         # 清空数据库后重新导入
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openpyxl import load_workbook  # noqa: E402

from core.calculator import Record, UnitRow, compute_chain  # noqa: E402
from core.db import Database  # noqa: E402

XLSX_DEFAULT = r"D:\10-403电费表-新.xlsx"
SHEET = "电费"
FIRST_DATA_ROW = 4
PRICE = 0.8

COL = {
    "date": 1,        # A 时间
    "unit": 2,        # B 楼层
    "meter": 3,       # C 电表数额
    "before_fee": 4,  # D 充值前剩余数额（元）
    "property": 5,    # E 物业报剩余电量（度）
    "common": 6,      # F 公共区域耗电量
    "before_kwh": 7,  # G 每户剩余总电量（度）
    "topup": 8,       # H 充值数额（元）
    "total_fee": 9,   # I 剩余总电费（元）
    "after_fee": 10,  # J 剩余电费额（元）
    "after_kwh": 11,  # K 充值后剩余电量（度）
}


def num(v) -> float | None:
    """宽松数值转换；无法转换或为空返回 None。"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def iso_date(s) -> str:
    y, m, d = str(s).split(".")
    return f"{int(y):04d}-{int(m):02d}-{int(d):02d}"


def parse_sheet(ws) -> list[tuple[Record, dict]]:
    """解析 sheet，返回 [(Record, excel值字典), ...]。

    excel 值字典结构: {"record": {F/I/K}, "units": {户名: {D/G/H/J/K...}}}
    用于导入后对账。
    """
    merged: dict[tuple[int, int], object] = {}
    for rng in ws.merged_cells.ranges:
        v = ws.cell(rng.min_row, rng.min_col).value
        for r in range(rng.min_row, rng.max_row + 1):
            for c in range(rng.min_col, rng.max_col + 1):
                merged[(r, c)] = v

    def mv(row: int, col: int):
        """取单元格的“视觉”值（合并区域所有格子返回左上角值）。"""
        return merged.get((row, col), ws.cell(row, col).value)

    result: list[tuple[Record, dict]] = []
    cur_record: Record | None = None
    cur_excel: dict | None = None

    for row in range(FIRST_DATA_ROW, ws.max_row + 1):
        if ws.cell(row, COL["date"]).value is not None:  # 新的记录块开始
            cur_record = Record(
                date=iso_date(ws.cell(row, COL["date"]).value),
                property_kwh=num(mv(row, COL["property"])) or 0.0,
                price=PRICE,
            )
            cur_excel = {
                "record": {
                    "F 公共区域耗电": num(mv(row, COL["common"])),
                    "I 剩余总电费": num(mv(row, COL["total_fee"])),
                    "K 充值后总电量": num(mv(row, COL["after_kwh"])),
                    "E 物业报电量": num(mv(row, COL["property"])),
                },
                "units": {},
            }
            result.append((cur_record, cur_excel))

        if cur_record is None:
            continue

        unit_name = ws.cell(row, COL["unit"]).value
        if unit_name is None:  # 非户数据行（空行等）
            continue

        topup = num(mv(row, COL["topup"])) or 0.0
        cur_record.units.append(
            UnitRow(
                unit=str(unit_name),
                meter_value=num(mv(row, COL["meter"])),
                topup=topup,
                # 暂时把 Excel 的 G 塞进 balance_before_kwh，初始行要用；
                # 普通行会在 compute_chain 中被重算覆盖
                balance_before_kwh=num(mv(row, COL["before_kwh"])),
            )
        )
        cur_excel["units"][str(unit_name)] = {
            "C 电表读数": num(mv(row, COL["meter"])),
            "D 充值前金额": num(mv(row, COL["before_fee"])),
            "G 充值前电量": num(mv(row, COL["before_kwh"])),
            "H 充值": topup,
            "J 充值后金额": num(mv(row, COL["after_fee"])),
        }

    return result


def compare(records: list[tuple[Record, dict]]) -> bool:
    """打印逐条对账结果，返回是否全部一致。"""
    total_cells = 0
    bad_cells = 0
    max_diff = 0.0

    def check(label: str, calc: float | None, excel: float | None) -> None:
        nonlocal total_cells, bad_cells, max_diff
        if calc is None or excel is None:
            return
        total_cells += 1
        diff = abs(calc - excel)
        max_diff = max(max_diff, diff)
        # 业务精度到 0.01；浮点末位误差（~1e-12）视为一致
        if diff >= 1e-6:
            bad_cells += 1
            print(f"    [不一致] {label}: 计算 {calc:.6f} vs Excel {excel:.6f} （差 {diff:.3g}）")

    for record, excel in records:
        tag = "初始行" if record.is_initial else "计  算"
        print(f"\n[{tag}] {record.date}")
        check("E 物业报电量", record.property_kwh, excel["record"]["E 物业报电量"])
        check("F 公共区域耗电", record.common_kwh, excel["record"]["F 公共区域耗电"])
        check("I 剩余总电费", record.total_fee, excel["record"]["I 剩余总电费"])
        check("K 充值后总电量", record.total_after_kwh, excel["record"]["K 充值后总电量"])
        for u in record.units:
            ex = excel["units"].get(u.unit, {})
            print(
                f"    {u.unit}: ΔC={u.delta_kwh if u.delta_kwh is not None else '-':>8} "
                f"G={u.balance_before_kwh:>9.2f} H={u.topup:>6.0f} "
                f"D={u.balance_before_fee:>8.2f} J={u.balance_after_fee:>8.2f}"
            )
            check(f"{u.unit} G 充值前电量", u.balance_before_kwh, ex.get("G 充值前电量"))
            check(f"{u.unit} D 充值前金额", u.balance_before_fee, ex.get("D 充值前金额"))
            check(f"{u.unit} J 充值后金额", u.balance_after_fee, ex.get("J 充值后金额"))

    print("\n" + "=" * 60)
    print(f"对账结果: 比对 {total_cells} 项, 不一致 {bad_cells} 项, 最大差异 {max_diff:.2e}")
    print("=" * 60)
    return bad_cells == 0


def main():
    parser = argparse.ArgumentParser(description="导入电费 Excel 历史数据")
    parser.add_argument("--xlsx", default=XLSX_DEFAULT, help="Excel 文件路径")
    parser.add_argument("--db", default=None, help="数据库路径")
    parser.add_argument("--dry-run", action="store_true", help="只对账，不写库")
    parser.add_argument("--force", action="store_true", help="清空数据库后重新导入")
    args = parser.parse_args()

    wb = load_workbook(args.xlsx, data_only=True)
    if SHEET not in wb.sheetnames:
        print(f"错误: 找不到工作表「{SHEET}」")
        sys.exit(1)
    ws = wb[SHEET]

    parsed = parse_sheet(ws)
    records = [r for r, _ in parsed]
    print(f"解析到 {len(records)} 条记录（{records[0].date} ~ {records[-1].date}）")

    compute_chain(records)
    all_ok = compare(parsed)

    if args.dry_run:
        print("dry-run: 未写入数据库")
        sys.exit(0 if all_ok else 2)

    if not all_ok:
        print("存在对账不一致，已中止导入（请先核对数据或通知开发者）")
        sys.exit(2)

    db = Database(args.db)
    if db.record_count() > 0 and not args.force:
        print(f"数据库已有 {db.record_count()} 条记录；如确认覆盖请加 --force")
        sys.exit(1)
    db.replace_all(records)

    # 回读验证
    loaded = db.list_records()
    assert len(loaded) == len(records), "回读记录数不符"
    print(f"已导入 {len(loaded)} 条记录 -> {db.path}")
    db.close()


if __name__ == "__main__":
    main()
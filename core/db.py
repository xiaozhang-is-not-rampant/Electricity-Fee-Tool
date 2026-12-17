# -*- coding: utf-8 -*-
"""SQLite 数据访问层。

数据文件默认位于项目/程序目录下的 data/electricity.db。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from core.calculator import Record, UnitRow, compute_chain

DEFAULT_UNITS = ["上（中间）", "下（右边）"]
DEFAULT_PRICE = 0.8

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS records (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    date            TEXT    NOT NULL,
    is_initial      INTEGER NOT NULL DEFAULT 0,
    property_kwh    REAL    NOT NULL,
    price           REAL    NOT NULL,
    common_kwh      REAL,
    total_after_kwh REAL,
    total_fee       REAL,
    note            TEXT    NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS readings (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id           INTEGER NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    unit                TEXT    NOT NULL,
    meter_value         REAL,
    topup               REAL    NOT NULL DEFAULT 0,
    delta_kwh           REAL,
    balance_before_kwh  REAL,
    balance_after_kwh   REAL,
    balance_before_fee  REAL,
    balance_after_fee   REAL,
    UNIQUE(record_id, unit)
);
"""


def get_data_dir() -> Path:
    """数据目录：打包后为 exe 同级的 data/，开发时为项目根的 data/。"""
    if getattr(sys, "frozen", False):  # PyInstaller
        base = Path(sys.executable).resolve().parent
    else:
        base = Path(__file__).resolve().parent.parent
    data_dir = base / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


class Database:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else get_data_dir() / "electricity.db"
        # check_same_thread=False：pywebview 的 js_api 回调在其它线程执行，
        # Python 3.11+ sqlite3 默认 serialized 模式，连接可安全跨线程使用。
        self.conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ------------------------------------------------------------------ 设置
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str):
        self.conn.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_units(self) -> list[str]:
        raw = self.get_setting("units")
        return json.loads(raw) if raw else list(DEFAULT_UNITS)

    def set_units(self, units: list[str]):
        self.set_setting("units", json.dumps(units, ensure_ascii=False))

    def get_price(self) -> float:
        return float(self.get_setting("price", str(DEFAULT_PRICE)))

    def set_price(self, price: float):
        self.set_setting("price", str(price))

    # ------------------------------------------------------------------ 记录
    def list_records(self) -> list[Record]:
        """按日期、id 顺序读取全部记录（含派生字段）。"""
        record_rows = self.conn.execute(
            "SELECT * FROM records ORDER BY date, id"
        ).fetchall()
        records: list[Record] = []
        for row in record_rows:
            reading_rows = self.conn.execute(
                "SELECT * FROM readings WHERE record_id = ? ORDER BY id", (row["id"],)
            ).fetchall()
            units = [
                UnitRow(
                    unit=r["unit"],
                    meter_value=r["meter_value"],
                    topup=r["topup"],
                    delta_kwh=r["delta_kwh"],
                    balance_before_kwh=r["balance_before_kwh"],
                    balance_after_kwh=r["balance_after_kwh"],
                    balance_before_fee=r["balance_before_fee"],
                    balance_after_fee=r["balance_after_fee"],
                )
                for r in reading_rows
            ]
            records.append(
                Record(
                    id=row["id"],
                    date=row["date"],
                    is_initial=bool(row["is_initial"]),
                    property_kwh=row["property_kwh"],
                    price=row["price"],
                    common_kwh=row["common_kwh"],
                    total_after_kwh=row["total_after_kwh"],
                    total_fee=row["total_fee"],
                    note=row["note"],
                    units=units,
                )
            )
        return records

    def record_count(self) -> int:
        return self.conn.execute("SELECT COUNT(*) AS c FROM records").fetchone()["c"]

    def _write_record(self, record: Record, record_id: int):
        """把一条记录的计算结果写入库（record_id 已存在或刚插入）。"""
        self.conn.execute(
            "UPDATE records SET date = ?, is_initial = ?, property_kwh = ?, price = ?, "
            "common_kwh = ?, total_after_kwh = ?, total_fee = ?, note = ? WHERE id = ?",
            (
                record.date,
                int(record.is_initial),
                record.property_kwh,
                record.price,
                record.common_kwh,
                record.total_after_kwh,
                record.total_fee,
                record.note,
                record_id,
            ),
        )
        self.conn.execute("DELETE FROM readings WHERE record_id = ?", (record_id,))
        for u in record.units:
            self.conn.execute(
                "INSERT INTO readings(record_id, unit, meter_value, topup, delta_kwh, "
                "balance_before_kwh, balance_after_kwh, balance_before_fee, balance_after_fee) "
                "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record_id,
                    u.unit,
                    u.meter_value,
                    u.topup,
                    u.delta_kwh,
                    u.balance_before_kwh,
                    u.balance_after_kwh,
                    u.balance_before_fee,
                    u.balance_after_fee,
                ),
            )
        record.id = record_id

    def replace_all(self, records: list[Record]):
        """清空并整体写入一批记录（导入用）。"""
        self.conn.execute("DELETE FROM readings")
        self.conn.execute("DELETE FROM records")
        self.conn.commit()
        self.recompute_all(records)
        self.conn.commit()

    def recompute_all(self, records: list[Record] | None = None):
        """从库中读出全部记录重算后写回（新增/编辑/删除后调用）。

        传入 records 时直接使用传入数据（导入场景）。
        """
        if records is None:
            records = self.list_records()
        compute_chain(records)
        for i, r in enumerate(records, start=1):
            if r.id is None:
                cur = self.conn.execute(
                    "INSERT INTO records(date, is_initial, property_kwh, price, "
                    "common_kwh, total_after_kwh, total_fee, note) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                    (r.date, int(r.is_initial), r.property_kwh, r.price, None, None, None, r.note),
                )
                self._write_record(r, cur.lastrowid)
            else:
                self._write_record(r, r.id)
        self.conn.commit()

    def insert_record(self, record: Record) -> Record:
        """插入一条新记录并按时间顺序全量重算。"""
        cur = self.conn.execute(
            "INSERT INTO records(date, is_initial, property_kwh, price, note) "
            "VALUES(?, ?, ?, ?, ?)",
            (record.date, int(record.is_initial), record.property_kwh, record.price, record.note),
        )
        record.id = cur.lastrowid
        self._write_record(record, record.id)
        self.conn.commit()
        self.recompute_all()
        return record

    def update_record(self, record: Record):
        """更新一条已存在的记录并全量重算。"""
        if record.id is None:
            raise ValueError("记录缺少 id，无法更新")
        self._write_record(record, record.id)
        self.conn.commit()
        self.recompute_all()

    def delete_record(self, record_id: int):
        self.conn.execute("DELETE FROM records WHERE id = ?", (record_id,))
        self.conn.commit()
        self.recompute_all()

    def latest_record(self) -> Record | None:
        records = self.list_records()
        return records[-1] if records else None
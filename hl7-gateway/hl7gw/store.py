"""SQLite store of the gateway: every message received, and the RIS/LIS worklist."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS message (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sender TEXT NOT NULL,
    control_id TEXT NOT NULL,
    type TEXT NOT NULL,
    raw TEXT NOT NULL,
    ack TEXT NOT NULL,
    ack_code TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (sender, control_id)
);
CREATE TABLE IF NOT EXISTS worklist (
    placer_order TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    service_code TEXT NOT NULL,
    service_name TEXT NOT NULL,
    accession TEXT,
    section TEXT,
    priority TEXT,
    status TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS patient (
    patient_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    birth_date TEXT,
    sex TEXT,
    last_event TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointment (
    appointment_id TEXT PRIMARY KEY,
    patient_id TEXT NOT NULL,
    start TEXT,
    status TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def seen(self, sender: str, control_id: str) -> str | None:
        row = self.db.execute("SELECT ack FROM message WHERE sender=? AND control_id=?", (sender, control_id)).fetchone()
        return row["ack"] if row else None

    def log(self, sender: str, control_id: str, kind: str, raw: str, ack: str, ack_code: str) -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO message(sender, control_id, type, raw, ack, ack_code) VALUES (?,?,?,?,?,?)",
            (sender, control_id, kind, raw, ack, ack_code),
        )

    def rows(self, table: str) -> list[dict]:
        if table not in {"message", "worklist", "patient", "appointment"}:
            raise ValueError(table)
        return [dict(r) for r in self.db.execute(f"SELECT * FROM {table} ORDER BY rowid DESC")]  # noqa: S608

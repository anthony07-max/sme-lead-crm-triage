"""SQLite CRM store for triaged leads, plus a Google Sheets-ready CSV export.

The database lives at data/crm.db (override with the CRM_DB_PATH environment variable,
which the tests use to point at a temporary file). All records in the demo are synthetic.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "crm.db"

COLUMNS = [
    "lead_id", "received_at", "channel", "customer_name", "raw_message", "niche", "service_type",
    "urgency", "postcode", "postcode_precision", "bedrooms", "lead_score", "lead_points",
    "quote_min_gbp", "quote_max_gbp", "quote_mid_gbp", "missing_fields", "needs_follow_up",
    "target_sla_minutes", "draft_reply", "engine", "status", "data_label", "created_at",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    lead_id TEXT PRIMARY KEY,
    received_at TEXT,
    channel TEXT,
    customer_name TEXT,
    raw_message TEXT NOT NULL,
    niche TEXT,
    service_type TEXT,
    urgency TEXT,
    postcode TEXT,
    postcode_precision TEXT,
    bedrooms INTEGER,
    lead_score TEXT,
    lead_points INTEGER,
    quote_min_gbp REAL,
    quote_max_gbp REAL,
    quote_mid_gbp REAL,
    missing_fields TEXT,
    needs_follow_up INTEGER,
    target_sla_minutes INTEGER,
    draft_reply TEXT,
    engine TEXT,
    status TEXT DEFAULT 'new',
    data_label TEXT DEFAULT 'SYNTHETIC',
    created_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_leads_score ON leads (lead_score);
CREATE INDEX IF NOT EXISTS idx_leads_urgency ON leads (urgency);
"""


def db_path() -> Path:
    return Path(os.getenv("CRM_DB_PATH", str(DEFAULT_DB)))


def connect(path: Path | str | None = None) -> sqlite3.Connection:
    p = Path(path) if path else db_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def reset(path: Path | str | None = None) -> None:
    with connect(path) as conn:
        conn.execute("DELETE FROM leads")


def next_lead_id(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT lead_id FROM leads WHERE lead_id LIKE 'LEAD-%' ORDER BY lead_id DESC LIMIT 1").fetchone()
    n = int(row[0].split("-")[1]) + 1 if row else 1
    return f"LEAD-{n:04d}"


def insert_lead(record: dict, path: Path | str | None = None) -> dict:
    """Insert a triaged lead. Assigns lead_id if missing. Returns the stored record."""
    with connect(path) as conn:
        rec = dict(record)
        rec.setdefault("lead_id", None)
        if not rec["lead_id"]:
            rec["lead_id"] = next_lead_id(conn)
        rec.setdefault("created_at", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
        rec.setdefault("status", "new")
        rec.setdefault("data_label", "SYNTHETIC")
        if isinstance(rec.get("missing_fields"), list):
            rec["missing_fields"] = "; ".join(rec["missing_fields"])
        rec["missing_fields"] = rec.get("missing_fields") or ""
        rec["needs_follow_up"] = int(bool(rec["missing_fields"]))
        qmin, qmax = rec.get("quote_min_gbp"), rec.get("quote_max_gbp")
        rec["quote_mid_gbp"] = round((qmin + qmax) / 2, 2) if qmin is not None and qmax is not None else None
        values = [rec.get(c) for c in COLUMNS]
        conn.execute(
            f"INSERT OR REPLACE INTO leads ({', '.join(COLUMNS)}) VALUES ({', '.join('?' * len(COLUMNS))})",
            values,
        )
        stored = conn.execute("SELECT * FROM leads WHERE lead_id = ?", (rec["lead_id"],)).fetchone()
    return dict(stored)


def list_leads(lead_score: str | None = None, urgency: str | None = None, niche: str | None = None,
              limit: int = 500, path: Path | str | None = None) -> list[dict]:
    q = "SELECT * FROM leads WHERE 1=1"
    params: list = []
    for col, val in (("lead_score", lead_score), ("urgency", urgency), ("niche", niche)):
        if val:
            q += f" AND {col} = ?"
            params.append(val)
    q += (" ORDER BY CASE urgency WHEN 'emergency' THEN 0 ELSE 1 END,"
          " CASE lead_score WHEN 'hot' THEN 0 WHEN 'warm' THEN 1 ELSE 2 END, received_at LIMIT ?")
    params.append(limit)
    with connect(path) as conn:
        return [dict(r) for r in conn.execute(q, params).fetchall()]


def leads_dataframe(path: Path | str | None = None) -> pd.DataFrame:
    with connect(path) as conn:
        return pd.read_sql_query("SELECT * FROM leads ORDER BY received_at, lead_id", conn)


def export_csv(out_path: Path | str, path: Path | str | None = None) -> Path:
    """Write a UTF-8 CSV with a header row that imports cleanly into Google Sheets."""
    df = leads_dataframe(path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False, encoding="utf-8")
    return out

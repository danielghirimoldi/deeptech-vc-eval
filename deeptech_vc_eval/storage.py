"""Lightweight local SQLite Deal Pipeline storage.

Persists every evaluated startup (<1 MB footprint, zero external database server)
so you can track pipeline stages, add partner notes, reload past IC memos, and
compare startups side-by-side.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import EvaluationReport

DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "dealflow.db"

PIPELINE_STATUSES = [
    "New",
    "Founder Call",
    "Deep DD",
    "IC Vote",
    "Invest",
    "Watchlist",
    "Pass",
]


def _connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS deals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            startup_name TEXT NOT NULL,
            stage TEXT NOT NULL,
            sector TEXT NOT NULL,
            verdict TEXT NOT NULL,
            overall_score REAL NOT NULL,
            trl_estimate INTEGER NOT NULL,
            science_risk TEXT NOT NULL,
            engineering_risk TEXT NOT NULL,
            commercial_risk TEXT NOT NULL,
            parity_prob REAL,
            pipeline_status TEXT NOT NULL DEFAULT 'New',
            partner_notes TEXT NOT NULL DEFAULT '',
            evaluated_at_utc TEXT NOT NULL,
            report_json TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def save_deal(
    report: EvaluationReport,
    db_path: Path = DEFAULT_DB_PATH,
    pipeline_status: Optional[str] = None,
) -> int:
    """Insert an evaluated startup into the local SQLite deal pipeline."""
    default_status = pipeline_status or (
        "Pass"
        if report.verdict in {"PASS", "OUT_OF_MANDATE"}
        else ("Deep DD" if report.verdict == "STRONG_INVEST" else "New")
    )
    parity = report.tea_result.prob_beats_incumbent if report.tea_result else None
    payload = json.dumps(report.to_dict())

    with _connect(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO deals (
                startup_name, stage, sector, verdict, overall_score, trl_estimate,
                science_risk, engineering_risk, commercial_risk, parity_prob,
                pipeline_status, partner_notes, evaluated_at_utc, report_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
            """,
            (
                report.startup_name,
                report.stage,
                report.sector,
                report.verdict,
                float(report.overall_score),
                int(report.trl_estimate),
                report.science_risk,
                report.engineering_risk,
                report.commercial_risk,
                parity,
                default_status,
                report.evaluated_at_utc,
                payload,
            ),
        )
        conn.commit()
        return int(cur.lastrowid or 0)


def list_deals(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    """Return all saved deals ordered by most recent first."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id, startup_name, stage, sector, verdict, overall_score, trl_estimate,
                   science_risk, engineering_risk, commercial_risk, parity_prob,
                   pipeline_status, partner_notes, evaluated_at_utc
            FROM deals
            ORDER BY id DESC
            """
        ).fetchall()
    return [dict(r) for r in rows]


def get_deal_record(deal_id: int, db_path: Path = DEFAULT_DB_PATH) -> Optional[Dict[str, Any]]:
    """Fetch a single deal including its full stored report JSON dictionary."""
    with _connect(db_path) as conn:
        row = conn.execute("SELECT * FROM deals WHERE id = ?", (deal_id,)).fetchone()
    if not row:
        return None
    rec = dict(row)
    rec["report_dict"] = json.loads(rec["report_json"])
    return rec


def update_deal_status(
    deal_id: int,
    pipeline_status: str,
    partner_notes: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Update pipeline stage and partner notes for a saved deal."""
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE deals SET pipeline_status = ?, partner_notes = ? WHERE id = ?",
            (pipeline_status, partner_notes, deal_id),
        )
        conn.commit()


def update_deal_report(
    deal_id: int,
    report: EvaluationReport,
    db_path: Path = DEFAULT_DB_PATH,
) -> None:
    """Persist an updated EvaluationReport JSON (e.g., after attaching custom Deal Terms)."""
    payload = json.dumps(report.to_dict())
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE deals SET report_json = ? WHERE id = ?",
            (payload, deal_id),
        )
        conn.commit()


def delete_deal(deal_id: int, db_path: Path = DEFAULT_DB_PATH) -> None:
    """Remove a deal from the local pipeline."""
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM deals WHERE id = ?", (deal_id,))
        conn.commit()


def deal_exists(startup_name: str, db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Check case-insensitively whether a startup has already been evaluated."""
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM deals WHERE LOWER(TRIM(startup_name)) = LOWER(TRIM(?)) LIMIT 1",
            (startup_name,),
        ).fetchone()
    return row is not None


def export_sanitized_deals(
    db_path: Path = DEFAULT_DB_PATH,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Export public, sanitized deal summaries (strips partner_notes & private docs)."""
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT startup_name, stage, sector, verdict, overall_score, trl_estimate,
                   science_risk, engineering_risk, commercial_risk, parity_prob,
                   evaluated_at_utc, report_json
            FROM deals
            ORDER BY overall_score DESC, id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    sanitized: List[Dict[str, Any]] = []
    for row in rows:
        rec = dict(row)
        summary = ""
        try:
            rep = json.loads(rec.pop("report_json", "{}"))
            summary = str(rep.get("executive_summary") or rep.get("summary") or "")[:400]
        except Exception:
            rec.pop("report_json", None)
        rec["summary"] = summary
        sanitized.append(rec)
    return sanitized

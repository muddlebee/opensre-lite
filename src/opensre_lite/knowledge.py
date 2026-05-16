"""SQLite knowledge base for incident storage and pattern matching."""

from __future__ import annotations

import json
import logging
import sqlite3
from typing import Any

logger = logging.getLogger(__name__)

_INIT_SQL = """
CREATE TABLE IF NOT EXISTS incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fingerprint TEXT NOT NULL,
    alert_name TEXT NOT NULL,
    service TEXT NOT NULL DEFAULT 'unknown',
    source TEXT NOT NULL DEFAULT 'unknown',
    template TEXT,
    root_cause TEXT,
    confidence TEXT,
    evidence TEXT,  -- JSON
    fix_applied TEXT,
    accurate INTEGER,  -- 1=true, 0=false, null=unknown
    duration_sec REAL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_fingerprint ON incidents(fingerprint);
CREATE INDEX IF NOT EXISTS idx_service ON incidents(service);
CREATE INDEX IF NOT EXISTS idx_created_at ON incidents(created_at);
CREATE INDEX IF NOT EXISTS idx_alert_name ON incidents(alert_name);
"""


class KnowledgeBase:
    """Persistent store for investigation history and pattern learning."""

    def __init__(self, db_path: str = "/data/opensre.db") -> None:
        self.db_path = db_path

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def init_schema(self) -> None:
        with self._conn() as conn:
            conn.executescript(_INIT_SQL)
            conn.commit()
        logger.info("Knowledge base initialized at %s", self.db_path)

    def store_incident(
        self,
        fingerprint: str,
        alert_name: str,
        service: str,
        source: str,
        template: str,
        root_cause: str,
        confidence: str,
        evidence: str,
        fix_applied: str | None = None,
        accurate: bool | None = None,
        duration_sec: float = 0.0,
    ) -> int:
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO incidents
                (fingerprint, alert_name, service, source, template,
                 root_cause, confidence, evidence, fix_applied, accurate, duration_sec)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fingerprint,
                    alert_name,
                    service,
                    source,
                    template,
                    root_cause,
                    confidence,
                    evidence,
                    fix_applied,
                    1 if accurate is True else (0 if accurate is False else None),
                    duration_sec,
                ),
            )
            conn.commit()
            return cur.lastrowid or 0

    def find_similar(self, fingerprint: str, days: int = 30) -> list[dict[str, Any]]:
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM incidents
                WHERE fingerprint = ?
                  AND created_at >= datetime('now', '-' || ? || ' days')
                ORDER BY created_at DESC
                """,
                (fingerprint, days),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_incidents(self, service: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        with self._conn() as conn:
            if service:
                rows = conn.execute(
                    "SELECT * FROM incidents WHERE service = ? ORDER BY created_at DESC LIMIT ?",
                    (service, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM incidents ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]

    def stats_for_fingerprint(self, fingerprint: str, days: int = 30) -> dict[str, Any]:
        with self._conn() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) as count,
                    AVG(duration_sec) as avg_duration,
                    root_cause,
                    COUNT(root_cause) as root_cause_count
                FROM incidents
                WHERE fingerprint = ?
                  AND created_at >= datetime('now', '-' || ? || ' days')
                GROUP BY root_cause
                ORDER BY root_cause_count DESC
                LIMIT 1
                """,
                (fingerprint, days),
            ).fetchone()

            total_row = conn.execute(
                """
                SELECT COUNT(*) as total FROM incidents
                WHERE fingerprint = ?
                  AND created_at >= datetime('now', '-' || ? || ' days')
                """,
                (fingerprint, days),
            ).fetchone()

            if not row:
                return {"count": 0}

            return {
                "count": total_row["total"] if total_row else 0,
                "most_common_root_cause": row["root_cause"],
                "root_cause_frequency": row["root_cause_count"],
                "avg_duration_sec": round(row["avg_duration"] or 0, 2),
            }

    def global_stats(self, days: int = 30) -> dict[str, Any]:
        with self._conn() as conn:
            total = conn.execute(
                "SELECT COUNT(*) as c FROM incidents WHERE created_at >= datetime('now', '-' || ? || ' days')",
                (days,),
            ).fetchone()["c"]

            top_patterns = conn.execute(
                """
                SELECT fingerprint, alert_name, COUNT(*) as c
                FROM incidents
                WHERE created_at >= datetime('now', '-' || ? || ' days')
                GROUP BY fingerprint
                ORDER BY c DESC
                LIMIT 5
                """,
                (days,),
            ).fetchall()

            return {
                "total_incidents": total,
                "top_patterns": [dict(r) for r in top_patterns],
            }

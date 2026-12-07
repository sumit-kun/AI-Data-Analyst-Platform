import json
from datetime import datetime, timezone
from typing import Any, Optional
from app.services.db.connection import get_rw_connection


class ReportStore:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _init_db(self) -> None:
        with get_rw_connection(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reports (
                    report_id TEXT PRIMARY KEY,
                    question TEXT NOT NULL,
                    status TEXT NOT NULL,
                    sql TEXT,
                    result_json TEXT,
                    chart_spec_json TEXT,
                    insights_json TEXT,
                    trace_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def save_report(self, report: dict[str, Any]) -> None:
        with get_rw_connection(self.db_path) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO reports
                (report_id, question, status, sql, result_json, chart_spec_json, insights_json, trace_json, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report["report_id"],
                    report["question"],
                    report.get("status", "success"),
                    report.get("sql", ""),
                    json.dumps(report.get("result", {})),
                    json.dumps(report.get("chart_spec", {})),
                    json.dumps(report.get("insights", [])),
                    json.dumps(report.get("trace", [])),
                    report.get("error"),
                    report.get("created_at") or datetime.now(timezone.utc).isoformat(),
                ),
            )
            conn.commit()

    def list_reports(self, limit: int = 50) -> list[dict[str, Any]]:
        with get_rw_connection(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT report_id, question, status, sql, created_at
                FROM reports ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        out = []
        for r in rows:
            sql = r["sql"] or ""
            out.append(
                {
                    "report_id": r["report_id"],
                    "question": r["question"],
                    "status": r["status"],
                    "created_at": r["created_at"],
                    "sql_preview": (sql[:140] + "…") if len(sql) > 140 else sql,
                }
            )
        return out

    def get_report(self, report_id: str) -> Optional[dict[str, Any]]:
        with get_rw_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM reports WHERE report_id = ?", (report_id,)).fetchone()
        if not row:
            return None
        return {
            "report_id": row["report_id"],
            "question": row["question"],
            "status": row["status"],
            "sql": row["sql"] or "",
            "result": json.loads(row["result_json"] or "{}"),
            "chart_spec": json.loads(row["chart_spec_json"] or "{}"),
            "insights": json.loads(row["insights_json"] or "[]"),
            "trace": json.loads(row["trace_json"] or "[]"),
            "error": row["error"],
            "created_at": row["created_at"],
        }

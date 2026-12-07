import time
from typing import Any
from app.services.db.connection import get_ro_connection


def run_sql_readonly(db_path: str, sql: str, timeout_ms: int = 5000, max_rows: int = 1000) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        with get_ro_connection(db_path) as conn:
            # SQLite timeout is in seconds (float ok)
            conn.execute(f"PRAGMA busy_timeout = {int(timeout_ms)}")
            # Defense-in-depth: prevent writes via query_only pragma when supported
            try:
                conn.execute("PRAGMA query_only = ON")
            except Exception:
                pass

            cur = conn.execute(sql)
            columns = [d[0] for d in cur.description] if cur.description else []
            # fetch at most max_rows + 1 to detect truncation
            fetched = cur.fetchmany(max_rows + 1)
            truncated = len(fetched) > max_rows
            rows = [list(r) for r in fetched[:max_rows]]
            row_count = len(rows)
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            return {
                "ok": True,
                "columns": columns,
                "rows": rows,
                "row_count": row_count,
                "truncated": truncated,
                "elapsed_ms": elapsed_ms,
                "error": None,
            }
    except Exception as e:
        elapsed_ms = int((time.perf_counter() - start) * 1000)
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "row_count": 0,
            "truncated": False,
            "elapsed_ms": elapsed_ms,
            "error": {"type": type(e).__name__, "message": str(e)},
        }

from typing import Any
import math
from datetime import datetime


def _is_numeric(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and not (isinstance(val, float) and math.isnan(val))


def _is_date_like(col_name: str, values: list[Any]) -> bool:
    name = col_name.lower()
    if any(k in name for k in ["date", "month", "week", "year", "day", "time"]):
        return True
    # Try parsing a few samples
    samples = [v for v in values[:10] if isinstance(v, str)]
    if not samples:
        return False
    hits = 0
    for s in samples:
        for fmt in ("%Y-%m-%d", "%Y-%m", "%Y-%m-%d %H:%M:%S", "%Y/%m/%d"):
            try:
                datetime.strptime(s[:19], fmt)
                hits += 1
                break
            except Exception:
                continue
    return hits >= max(1, len(samples) // 2)


def choose_chart_spec(question: str, columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    if not columns or not rows:
        return {"type": "table", "title": "No data", "x": None, "y": None}

    # Build column -> values
    col_values: dict[str, list[Any]] = {c: [] for c in columns}
    for r in rows:
        for i, c in enumerate(columns):
            col_values[c].append(r[i] if i < len(r) else None)

    numeric_cols = [c for c in columns if sum(1 for v in col_values[c] if _is_numeric(v)) >= max(1, int(0.6 * len(rows)))]
    non_numeric_cols = [c for c in columns if c not in numeric_cols]

    # Prefer date-like x axis with numeric y
    date_cols = [c for c in columns if _is_date_like(c, col_values[c])]
    if date_cols and numeric_cols:
        x = date_cols[0]
        y = numeric_cols[0] if numeric_cols[0] != x else (numeric_cols[1] if len(numeric_cols) > 1 else numeric_cols[0])
        return {"type": "line", "x": x, "y": y, "title": _title_from_question(question, y, x)}

    # Category comparison
    if non_numeric_cols and numeric_cols:
        x = non_numeric_cols[0]
        y = numeric_cols[0]
        if len(rows) <= 8 and ("share" in question.lower() or "rate" in question.lower() or "distribution" in question.lower()):
            return {"type": "pie", "names": x, "values": y, "title": _title_from_question(question, y, x)}
        return {"type": "bar", "x": x, "y": y, "title": _title_from_question(question, y, x)}

    # Two numeric columns -> bar/line fallback
    if len(numeric_cols) >= 2:
        return {"type": "bar", "x": numeric_cols[0], "y": numeric_cols[1], "title": _title_from_question(question, numeric_cols[1], numeric_cols[0])}

    return {"type": "table", "title": "Results", "x": None, "y": None}


def _title_from_question(question: str, y: str | None, x: str | None) -> str:
    q = question.strip().rstrip("?")
    if len(q) <= 70:
        return q
    if y and x:
        return f"{y} by {x}"
    return "Analysis Result"


def analyze_results(question: str, columns: list[str], rows: list[list[Any]]) -> dict[str, Any]:
    issues: list[str] = []
    if not rows:
        issues.append("Query returned no rows.")
    if len(rows) > 0 and len(columns) == 0:
        issues.append("Query returned rows but no columns metadata.")
    # null-heavy check
    if rows and columns:
        total = len(rows) * len(columns)
        nulls = 0
        for r in rows:
            for i in range(len(columns)):
                v = r[i] if i < len(r) else None
                if v is None:
                    nulls += 1
        if total > 0 and (nulls / total) > 0.4:
            issues.append("Result contains many null values (>40%).")
    # negative revenue/sales sanity check
    for i, c in enumerate(columns):
        lname = c.lower()
        if any(k in lname for k in ["revenue", "sales", "amount", "total"]):
            for r in rows[:50]:
                v = r[i] if i < len(r) else None
                if isinstance(v, (int, float)) and v < 0:
                    issues.append(f"Found negative values in '{c}' (may be expected, but worth checking).")
                    break
    chart_spec = choose_chart_spec(question, columns, rows)
    return {"ok": len([i for i in issues if i == "Query returned no rows."]) == 0, "issues": issues, "chart_spec": chart_spec}

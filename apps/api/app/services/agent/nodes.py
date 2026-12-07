import json
import re
import time
from typing import Any

from langchain_core.messages import HumanMessage

from app.core.config import settings
from app.services.agent.llm import get_llm
from app.services.agent.prompts import PLAN_PROMPT, SQL_PROMPT, REPAIR_PROMPT, INSIGHTS_PROMPT
from app.services.agent.state import AgentState
from app.services.tools.schema_tool import get_schema, schema_to_prompt_text
from app.services.tools.sql_validator import validate_sql
from app.services.tools.sql_executor import run_sql_readonly
from app.services.tools.chart_selector import analyze_results
from app.services.dataset_store import resolve_db_path


def _db_path_for_state(state: AgentState) -> str:
    db_id = state.get("db_id") or "sales_demo"
    return resolve_db_path(db_id)


def _now_ms() -> float:
    return time.perf_counter() * 1000


def _trace(state: AgentState, node: str, status: str, start_ms: float, summary: str = "", attempt: int | None = None) -> dict[str, Any]:
    entry = {
        "node": node,
        "status": status,
        "ms": int(_now_ms() - start_ms),
        "summary": summary,
        "attempt": state.get("attempt", 0) if attempt is None else attempt,
    }
    trace = list(state.get("trace", []))
    trace.append(entry)
    return {"trace": trace}


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    # try direct JSON
    try:
        return json.loads(text)
    except Exception:
        pass
    # try fenced block or first {...}
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        return json.loads(m.group(0))
    raise ValueError("LLM did not return valid JSON")


def _extract_sql(text: str) -> str:
    t = text.strip()
    # remove markdown fences
    t = re.sub(r"^`[a-zA-Z]*\n?", "", t)
    t = re.sub(r"\n?`$", "", t)
    # if it contains explanation lines, try to grab first SELECT/WITH block
    m = re.search(r"(?is)\b(with|select)\b.*", t)
    if m:
        t = m.group(0)
    return t.strip().rstrip(";")


def plan_question(state: AgentState) -> AgentState:
    start = _now_ms()
    question = state["question"]
    # Schema may not be loaded yet; plan with placeholder then refine after schema? We'll fetch schema first in graph order.
    # But for robustness, handle missing schema.
    schema_summary = state.get("schema_summary") or "(schema not loaded yet)"
    try:
        llm = get_llm()
        msg = PLAN_PROMPT.format(schema=schema_summary, question=question)
        resp = llm.invoke([HumanMessage(content=msg)])
        data = _extract_json(resp.content if isinstance(resp.content, str) else str(resp.content))
        plan = data.get("plan") or ["Inspect schema", "Generate SQL", "Execute and validate"]
        relevant_tables = data.get("relevant_tables") or []
        if not isinstance(plan, list):
            plan = [str(plan)]
        if not isinstance(relevant_tables, list):
            relevant_tables = []
        out = {
            "plan": [str(p) for p in plan],
            "relevant_tables": [str(t) for t in relevant_tables],
            "status": "running",
        }
        out.update(_trace(state, "plan_question", "ok", start, f"Planned {len(out['plan'])} steps; tables={out['relevant_tables'][:5]}"))
        return out
    except Exception as e:
        # Fallback plan (keeps system working even if LLM hiccups here)
        out = {
            "plan": [
                "Inspect schema and identify relevant tables/columns",
                "Generate a read-only SQL query answering the question",
                "Execute and validate results, then chart and summarize",
            ],
            "relevant_tables": [],
            "status": "running",
        }
        out.update(_trace(state, "plan_question", "fallback", start, f"Planner fallback: {e}"))
        return out


def fetch_schema(state: AgentState) -> AgentState:
    start = _now_ms()
    db_path = _db_path_for_state(state)
    schema = get_schema(db_path)
    summary = schema_to_prompt_text(schema)
    out = {"schema": schema, "schema_summary": summary}
    out.update(_trace(state, "fetch_schema", "ok", start, f"Loaded {len(schema.get('tables', []))} tables for db='{state.get('db_id','sales_demo')}'"))
    return out


def generate_sql(state: AgentState) -> AgentState:
    start = _now_ms()
    llm = get_llm()
    prompt = SQL_PROMPT.format(
        schema=state.get("schema_summary", ""),
        plan="\n".join(f"- {p}" for p in state.get("plan", [])),
        question=state["question"],
        max_rows=settings.MAX_SQL_ROWS,
    )
    resp = llm.invoke([HumanMessage(content=prompt)])
    sql = _extract_sql(resp.content if isinstance(resp.content, str) else str(resp.content))
    out = {"sql_draft": sql, "sql": sql, "sql_error": None}
    out.update(_trace(state, "generate_sql", "ok", start, f"Generated SQL ({len(sql)} chars)"))
    return out


def validate_sql_node(state: AgentState) -> AgentState:
    start = _now_ms()
    schema = state.get("schema", {})
    allowed = {t["name"] for t in schema.get("tables", [])}
    sql = state.get("sql") or state.get("sql_draft") or ""
    result = validate_sql(sql, allowed_tables=allowed, max_limit=settings.MAX_SQL_ROWS)
    out = {
        "validation_ok": bool(result["ok"]),
        "validation_issues": result.get("errors", []),
        "sql": result.get("normalized_sql") or sql,
    }
    if result["ok"]:
        out["sql_error"] = None
        out.update(_trace(state, "validate_sql", "ok", start, "SQL passed static validation"))
    else:
        err = "; ".join(result.get("errors", []))
        out["sql_error"] = err
        out.update(_trace(state, "validate_sql", "error", start, err[:300]))
    return out


def execute_sql(state: AgentState) -> AgentState:
    start = _now_ms()
    db_path = _db_path_for_state(state)
    sql = state.get("sql", "")
    res = run_sql_readonly(db_path, sql, timeout_ms=settings.SQL_TIMEOUT_MS, max_rows=settings.MAX_SQL_ROWS)
    if res.get("ok"):
        out = {
            "result_columns": res["columns"],
            "result_rows": res["rows"],
            "row_count": res["row_count"],
            "truncated": res["truncated"],
            "execution_ms": res["elapsed_ms"],
            "sql_error": None,
        }
        out.update(_trace(state, "execute_sql", "ok", start, f"Returned {res['row_count']} rows in {res['elapsed_ms']}ms"))
        return out
    else:
        err = res.get("error") or {"message": "Unknown SQL execution error"}
        msg = f"{err.get('type','Error')}: {err.get('message','')}"
        out = {
            "result_columns": [],
            "result_rows": [],
            "row_count": 0,
            "truncated": False,
            "execution_ms": res.get("elapsed_ms", 0),
            "sql_error": msg,
        }
        out.update(_trace(state, "execute_sql", "error", start, msg[:300]))
        return out


def repair_sql(state: AgentState) -> AgentState:
    start = _now_ms()
    attempt = int(state.get("attempt", 0)) + 1
    llm = get_llm()
    prompt = REPAIR_PROMPT.format(
        schema=state.get("schema_summary", ""),
        question=state["question"],
        sql=state.get("sql") or state.get("sql_draft") or "",
        error=state.get("sql_error") or "Unknown error",
        max_rows=settings.MAX_SQL_ROWS,
    )
    resp = llm.invoke([HumanMessage(content=prompt)])
    fixed = _extract_sql(resp.content if isinstance(resp.content, str) else str(resp.content))
    out = {
        "sql_draft": fixed,
        "sql": fixed,
        "attempt": attempt,
        # clear previous execution error so routing is based on new validation/execution
        "sql_error": None,
    }
    out.update(_trace(state, "repair_sql", "ok", start, f"Repair attempt {attempt} generated", attempt=attempt))
    return out


def analyze_results_node(state: AgentState) -> AgentState:
    start = _now_ms()
    analysis = analyze_results(
        question=state["question"],
        columns=state.get("result_columns", []),
        rows=state.get("result_rows", []),
    )
    out = {
        "chart_spec": analysis.get("chart_spec", {"type": "table"}),
        "validation_issues": (state.get("validation_issues") or []) + analysis.get("issues", []),
        "validation_ok": bool(analysis.get("ok", False)) and not state.get("sql_error"),
    }
    out.update(_trace(state, "analyze_results", "ok", start, f"Chart={out['chart_spec'].get('type')} issues={len(analysis.get('issues',[]))}"))
    return out


def generate_insights(state: AgentState) -> AgentState:
    start = _now_ms()
    cols = state.get("result_columns", [])
    rows = state.get("result_rows", [])
    preview_rows = rows[:20]
    try:
        llm = get_llm()
        prompt = INSIGHTS_PROMPT.format(
            question=state["question"],
            sql=state.get("sql", ""),
            columns=json.dumps(cols),
            rows=json.dumps(preview_rows, default=str),
            row_count=state.get("row_count", len(rows)),
            truncated=state.get("truncated", False),
        )
        resp = llm.invoke([HumanMessage(content=prompt)])
        data = _extract_json(resp.content if isinstance(resp.content, str) else str(resp.content))
        insights = data.get("insights") or []
        if not isinstance(insights, list):
            insights = [str(insights)]
        insights = [str(i).strip() for i in insights if str(i).strip()][:4]
        if not insights:
            raise ValueError("No insights returned")
        out = {"insights": insights}
        out.update(_trace(state, "generate_insights", "ok", start, f"Generated {len(insights)} insights"))
        return out
    except Exception as e:
        # Deterministic fallback insight
        fallback = []
        if not rows:
            fallback.append("The query returned 0 rows, so there is no matching data for the current filters.")
        else:
            fallback.append(f"The query returned {state.get('row_count', len(rows))} row(s); preview shows columns: {', '.join(cols[:6])}.")
            if state.get("truncated"):
                fallback.append(f"Results were truncated to {len(rows)} rows; consider narrowing filters for a full view.")
        out = {"insights": fallback}
        out.update(_trace(state, "generate_insights", "fallback", start, f"Insight fallback: {e}"))
        return out


def finalize(state: AgentState) -> AgentState:
    start = _now_ms()
    has_error = bool(state.get("sql_error")) and not state.get("result_rows")
    # If we got here after retries exhausted, mark failed
    status = "failed" if has_error else "success"
    error = state.get("sql_error") if status == "failed" else None
    out = {"status": status, "error": error}
    out.update(_trace(state, "finalize", "ok", start, f"Final status={status}"))
    return out




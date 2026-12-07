from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    question: str
    db_id: str
    schema: dict[str, Any]
    schema_summary: str
    plan: list[str]
    relevant_tables: list[str]
    sql_draft: str
    sql: str
    sql_error: str | None
    attempt: int
    result_columns: list[str]
    result_rows: list[list[Any]]
    row_count: int
    truncated: bool
    execution_ms: int
    validation_ok: bool
    validation_issues: list[str]
    chart_spec: dict[str, Any]
    insights: list[str]
    trace: list[dict[str, Any]]
    status: str  # success|failed
    error: str | None

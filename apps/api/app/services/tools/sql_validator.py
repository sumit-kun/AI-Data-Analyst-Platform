from typing import Any
import sqlglot
from sqlglot import exp


FORBIDDEN_TYPES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Alter,
    exp.Create,
    exp.Merge,
    exp.Command,
    exp.Set,
    exp.Use,
    exp.Grant,
    exp.Revoke,
)


def _extract_table_names(statement: exp.Expression) -> set[str]:
    names: set[str] = set()
    for t in statement.find_all(exp.Table):
        # ignore CTE alias references that appear as tables? real tables have names
        name = t.name
        if name:
            names.add(name)
    # remove CTE names (they are not physical tables)
    cte_names = {cte.alias_or_name for cte in statement.find_all(exp.CTE) if cte.alias_or_name}
    return {n for n in names if n not in cte_names}


def _has_limit(statement: exp.Expression) -> bool:
    return statement.find(exp.Limit) is not None


def _add_limit(statement: exp.Expression, limit: int) -> exp.Expression:
    limited = statement.copy()
    limited.set("limit", exp.Limit(expression=exp.Literal.number(limit)))
    return limited


def validate_sql(sql: str, allowed_tables: set[str], max_limit: int = 1000) -> dict[str, Any]:
    errors: list[str] = []
    if not sql or not sql.strip():
        return {"ok": False, "errors": ["SQL is empty."], "normalized_sql": ""}

    cleaned = sql.strip().strip(";")
    try:
        statements = sqlglot.parse(cleaned, read="sqlite")
    except Exception as e:
        return {"ok": False, "errors": [f"SQL parse error: {e}"], "normalized_sql": ""}

    statements = [s for s in statements if s is not None]
    if len(statements) != 1:
        return {"ok": False, "errors": ["Only a single SQL statement is allowed."], "normalized_sql": ""}

    stmt = statements[0]

    # Must be SELECT or WITH ... SELECT
    if not isinstance(stmt, (exp.Select, exp.Query)):
        # some WITH queries parse as Select with with_ clause; but be safe
        if stmt.find(exp.Select) is None:
            errors.append("Only SELECT queries (including CTEs) are allowed.")

    # Forbid dangerous node types anywhere in tree
    for t in FORBIDDEN_TYPES:
        if stmt.find(t) is not None:
            errors.append(f"Forbidden SQL operation detected: {t.__name__}.")
            break

    # Also block if top-level is not a Select-like query
    if not isinstance(stmt, exp.Select) and not (isinstance(stmt, exp.Query) and stmt.find(exp.Select) is not None):
        errors.append("Query must be a SELECT statement.")

    # Block unknown tables (allow CTE aliases)
    referenced = _extract_table_names(stmt)
    unknown = sorted([t for t in referenced if t not in allowed_tables])
    if unknown:
        errors.append(f"Unknown or disallowed tables referenced: {', '.join(unknown)}")

    # Enforce LIMIT
    normalized_stmt = stmt
    if isinstance(stmt, exp.Select) or stmt.find(exp.Select) is not None:
        # If it's a union/query, wrap limit at top level when missing
        if not _has_limit(stmt):
            normalized_stmt = _add_limit(stmt, max_limit)
        else:
            # If limit exists but is larger than max, clamp it
            lim = stmt.find(exp.Limit)
            try:
                if lim and lim.expression and isinstance(lim.expression, exp.Literal):
                    val = int(lim.expression.this)
                    if val > max_limit:
                        lim.set("expression", exp.Literal.number(max_limit))
                        normalized_stmt = stmt
            except Exception:
                pass

    normalized_sql = normalized_stmt.sql(dialect="sqlite")
    ok = len(errors) == 0
    return {"ok": ok, "errors": errors, "normalized_sql": normalized_sql}

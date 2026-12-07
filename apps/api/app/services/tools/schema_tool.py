from typing import Any
from app.services.db.connection import get_ro_connection


def get_schema(db_path: str) -> dict[str, Any]:
    tables: list[dict[str, Any]] = []
    with get_ro_connection(db_path) as conn:
        table_rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        for tr in table_rows:
            name = tr["name"]
            cols = conn.execute(f"PRAGMA table_info('{name}')").fetchall()
            fks = conn.execute(f"PRAGMA foreign_key_list('{name}')").fetchall()
            columns = []
            for c in cols:
                columns.append(
                    {
                        "name": c["name"],
                        "type": c["type"] or "",
                        "nullable": not bool(c["notnull"]),
                        "primary_key": bool(c["pk"]),
                    }
                )
            foreign_keys = [
                {
                    "from": fk["from"],
                    "to_table": fk["table"],
                    "to": fk["to"],
                }
                for fk in fks
            ]
            tables.append({"name": name, "columns": columns, "foreign_keys": foreign_keys})
    return {"tables": tables}


def get_table_sample(db_path: str, table_name: str, limit: int = 5) -> dict[str, Any]:
    # table_name is validated against schema by caller
    with get_ro_connection(db_path) as conn:
        rows = conn.execute(f'SELECT * FROM "{table_name}" LIMIT ?', (limit,)).fetchall()
        if not rows:
            # still return columns
            cols = conn.execute(f"PRAGMA table_info('{table_name}')").fetchall()
            return {"columns": [c["name"] for c in cols], "rows": []}
        columns = list(rows[0].keys())
        data = [list(r) for r in rows]
    return {"columns": columns, "rows": data}


def schema_to_prompt_text(schema: dict[str, Any]) -> str:
    lines: list[str] = []
    for t in schema.get("tables", []):
        cols = []
        for c in t.get("columns", []):
            flags = []
            if c.get("primary_key"):
                flags.append("PK")
            col = f"{c['name']} {c.get('type','')}".strip()
            if flags:
                col += f" ({','.join(flags)})"
            cols.append(col)
        lines.append(f"- {t['name']}: {', '.join(cols)}")
        fks = t.get("foreign_keys") or []
        if fks:
            fk_str = ", ".join([f"{fk['from']} -> {fk['to_table']}.{fk['to']}" for fk in fks])
            lines.append(f"  FKs: {fk_str}")
    return "\n".join(lines)

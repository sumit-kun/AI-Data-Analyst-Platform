from langgraph.graph import StateGraph, START, END
from app.core.config import settings
from app.services.agent.state import AgentState
from app.services.agent.nodes import (
    plan_question,
    fetch_schema,
    generate_sql,
    validate_sql_node,
    execute_sql,
    repair_sql,
    analyze_results_node,
    generate_insights,
    finalize,
)


def route_after_validation(state: AgentState) -> str:
    if state.get("validation_ok"):
        return "execute_sql"
    if int(state.get("attempt", 0)) < settings.MAX_RETRIES:
        return "repair_sql"
    return "finalize"


def route_after_execution(state: AgentState) -> str:
    if not state.get("sql_error"):
        return "analyze_results"
    if int(state.get("attempt", 0)) < settings.MAX_RETRIES:
        return "repair_sql"
    return "finalize"


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("plan_question", plan_question)
    g.add_node("fetch_schema", fetch_schema)
    g.add_node("generate_sql", generate_sql)
    g.add_node("validate_sql", validate_sql_node)
    g.add_node("execute_sql", execute_sql)
    g.add_node("repair_sql", repair_sql)
    g.add_node("analyze_results", analyze_results_node)
    g.add_node("generate_insights", generate_insights)
    g.add_node("finalize", finalize)

    # Schema first so planner is grounded
    g.add_edge(START, "fetch_schema")
    g.add_edge("fetch_schema", "plan_question")
    g.add_edge("plan_question", "generate_sql")
    g.add_edge("generate_sql", "validate_sql")

    g.add_conditional_edges(
        "validate_sql",
        route_after_validation,
        {
            "execute_sql": "execute_sql",
            "repair_sql": "repair_sql",
            "finalize": "finalize",
        },
    )

    # After repair, re-validate
    g.add_edge("repair_sql", "validate_sql")

    g.add_conditional_edges(
        "execute_sql",
        route_after_execution,
        {
            "analyze_results": "analyze_results",
            "repair_sql": "repair_sql",
            "finalize": "finalize",
        },
    )

    g.add_edge("analyze_results", "generate_insights")
    g.add_edge("generate_insights", "finalize")
    g.add_edge("finalize", END)

    return g.compile()


agent_graph = build_graph()


def run_agent(question: str, db_id: str = "") -> AgentState:
    initial: AgentState = {
        "question": question,
        "db_id": db_id,
        "attempt": 0,
        "trace": [],
        "validation_issues": [],
        "insights": [],
        "status": "running",
    }
    result = agent_graph.invoke(initial)
    return result

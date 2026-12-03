"""LangGraph wiring for the supervisor. Every edge is explicit. Specialists always return to the supervisor."""

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from ..agents.base import RunDeps
from ..agents.planning import make_planning
from ..agents.retrieval import make_retrieval
from ..agents.reviewer import make_reviewer
from ..agents.supervisor import make_supervisor
from ..agents.writing import make_writing
from .actions import make_actions
from .state import RunState

WORKERS = ("retrieval", "planning", "writing", "reviewer", "actions")


def _finish(deps: RunDeps):
    async def finish(state: dict) -> dict:
        return {"next": "finish", "route_reason": state.get("route_reason", "")}

    return finish


def build_graph(deps: RunDeps):
    graph = StateGraph(RunState)
    graph.add_node("supervisor", deps.trace.wrap("agent.supervisor", make_supervisor(deps)))
    graph.add_node("retrieval", deps.trace.wrap("agent.retrieval", make_retrieval(deps)))
    graph.add_node("planning", deps.trace.wrap("agent.planning", make_planning(deps)))
    graph.add_node("writing", deps.trace.wrap("agent.writing", make_writing(deps)))
    graph.add_node("reviewer", deps.trace.wrap("agent.reviewer", make_reviewer(deps)))
    graph.add_node("actions", deps.trace.wrap("agent.actions", make_actions(deps)))
    graph.add_node("finish", deps.trace.wrap("agent.finish", _finish(deps)))
    graph.add_edge(START, "supervisor")
    for worker in WORKERS:
        graph.add_edge(worker, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        lambda state: state["next"],
        {
            "retrieval": "retrieval",
            "planning": "planning",
            "writing": "writing",
            "reviewer": "reviewer",
            "actions": "actions",
            "finish": "finish",
        },
    )
    graph.add_edge("finish", END)
    return graph.compile()

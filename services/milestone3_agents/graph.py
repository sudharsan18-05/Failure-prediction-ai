from langgraph.graph import END, START, StateGraph

from services.milestone3_agents.finance_agent import finance_node
from services.milestone3_agents.research_agent import research_node
from services.milestone3_agents.shared import AgentState, guard_node, load_context, router_node
from services.milestone3_agents.what_if_agent import what_if_node


def build_agent_graph():
    graph = StateGraph(AgentState)
    graph.add_node("load_context", load_context)
    graph.add_node("router", router_node)
    graph.add_node("finance", finance_node)
    graph.add_node("research", research_node)
    graph.add_node("what_if", what_if_node)
    graph.add_node("guard", guard_node)
    graph.add_edge(START, "load_context")
    graph.add_edge("load_context", "router")
    graph.add_conditional_edges("router", lambda state: state.get("selected_agent") or "ambiguous", {
        "finance": "finance", "research": "research", "what_if": "what_if", "ambiguous": END,
    })
    for node in ("finance", "research", "what_if"):
        graph.add_edge(node, "guard")
    graph.add_edge("guard", END)
    return graph.compile()


def run_agent_graph(state: AgentState):
    return build_agent_graph().invoke(state)

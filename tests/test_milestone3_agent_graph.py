from services.milestone3_agents import build_agent_graph
from services.milestone3_agents.shared import load_context, route_question


def test_load_context_copies_supplied_context_without_database_access():
    project = {"budget": 1000}
    state = load_context({"project_id": 7, "project_context": project, "question": "Will money last?"})
    assert state["project_id"] == 7
    assert state["project_context"] == project
    assert state["project_context"] is not project
    assert state["agent_output"] is None


def test_question_router_selects_three_supported_intents():
    assert route_question("Will my money last until launch?") == "finance"
    assert route_question("What regulations apply to this industry?") == "research"
    assert route_question("What if I add two engineers?") == "what_if"


def test_question_router_marks_ambiguous_and_unmatched_questions():
    assert route_question("Should I increase funding based on new regulations?") == "ambiguous"
    assert route_question("Hello") == "ambiguous"


def test_graph_routes_to_selected_contract_node_or_ends_ambiguous():
    graph = build_agent_graph()
    finance = graph.invoke({"question": "Will my money last until launch?", "project_id": 1,
                            "project_context": {}, "market_analysis": None, "assessment": None})
    ambiguous = graph.invoke({"question": "Hello", "project_id": 1,
                              "project_context": {}, "market_analysis": None, "assessment": None})
    assert finance["selected_agent"] == "finance"
    assert finance["agent_status"] == "complete"
    assert finance["agent_output"].calculation_results == {}
    assert ambiguous["selected_agent"] is None
    assert ambiguous["agent_status"] == "ambiguous"

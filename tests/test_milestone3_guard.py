from services.milestone3_agents.graph import build_agent_graph
from services.milestone3_agents.shared import FinanceOutput, ResearchOutput, WhatIfOutput, guard_node


def _base(output, selected="finance", **extra):
    return {"selected_agent": selected, "agent_status": "complete", "agent_output": output,
            "question": "Will my money last until launch?", "project_context": {"runway_months": 12, "target_launch_months": 6},
            "market_analysis": None, "assessment": None, "errors": [], **extra}


def test_guard_accepts_valid_finance_output_and_preserves_missing_inputs():
    output = FinanceOutput(answer="Runway covers launch.", calculation_results={"runway_months": 12,
        "target_launch_months": 6, "runway_shortfall_months": 0, "runway_surplus_months": 6},
        calculation_table=[{"result": "Runway shortfall", "value": 0}, {"result": "Runway surplus", "value": 6}],
        missing_inputs=["monthly_burn"], limitations=["Budget is not secured funding."])
    result = guard_node(_base(output))
    assert result["validation_status"] == "valid"
    assert result["agent_status"] == "complete"
    assert result["agent_output"].missing_inputs == ["monthly_burn"]


def test_guard_rejects_inconsistent_finance_result():
    output = FinanceOutput(answer="Runway covers launch.", calculation_results={"runway_months": 12,
        "target_launch_months": 6, "runway_shortfall_months": 4, "runway_surplus_months": 0})
    result = guard_node(_base(output))
    assert result["agent_status"] == "error"
    assert result["agent_output"] is None
    assert result["validation_status"] == "invalid"


def test_guard_rejects_empty_success_answer():
    result = guard_node(_base(FinanceOutput(answer=" ")))
    assert result["agent_status"] == "error"


def test_guard_accepts_sourced_research_and_rejects_missing_source():
    source = {"source_id": "S1", "title": "Report", "url": "https://example.org",
              "supporting_excerpt": "A cited claim."}
    output = ResearchOutput(answer="A cited claim.", claims=[{"claim": "A cited claim.", "source_ids": ["S1"]}],
                            sources_used=[source], status="complete")
    assert guard_node(_base(output, "research", market_analysis={"quality_metadata": {"sources": [source]}}))["validation_status"] == "valid"
    bad = output.model_copy(update={"claims": [{"claim": "A cited claim.", "source_ids": ["S2"]}]})
    assert guard_node(_base(bad, "research", market_analysis={"quality_metadata": {"sources": [source]}}))["agent_status"] == "error"


def test_guard_rejects_research_claim_without_supporting_excerpt():
    output = ResearchOutput(answer="Unsupported.", claims=[{"claim": "Unsupported.", "source_ids": ["S1"]}],
                            sources_used=[{"source_id": "S1", "title": "No excerpt", "url": "https://example.org"}], status="complete")
    result = guard_node(_base(output, "research"))
    assert result["validation_status"] == "invalid"


def test_guard_accepts_ungrounded_research_without_sources():
    output = ResearchOutput(answer="AI-generated, unverified: Consider the supplied context.",
                            limitations=["Not externally verified."], status="ungrounded")
    assert guard_node(_base(output, "research"))["validation_status"] == "valid"
    fabricated = output.model_copy(update={"claims": [{"claim": "Fake citation", "source_ids": ["S1"]}]})
    assert guard_node(_base(fabricated, "research"))["agent_status"] == "error"


def test_guard_rejects_what_if_changed_scores_that_do_not_match_calculation():
    output = WhatIfOutput(answer="Changed.", applied_modifications={"runway_months": 12},
        before_scores={"overall_risk_score": 55, "feasibility_score": 60, "success_probability": 52},
        after_scores={"overall_risk_score": 4, "feasibility_score": 99, "success_probability": 90},
        changed_metrics=["overall_risk_score", "feasibility_score", "success_probability"], status="complete")
    project = {"runway_months": 6, "target_launch_months": 12}
    result = guard_node(_base(output, "what_if", project_context=project,
        assessment={"risk_assessment": {"overall_risk_score": 55}, "feasibility": {"feasibility_score": 60},
                    "success_prediction": {"success_probability": 52}}))
    assert result["agent_status"] == "error"


def test_guard_detects_original_context_mutation():
    state = _base(WhatIfOutput(answer="No changes.", status="complete"), "what_if",
                  original_project_context={"runway_months": 12, "target_launch_months": 6})
    state["project_context"]["runway_months"] = 1
    result = guard_node(state)
    assert result["agent_status"] == "error"


def test_guard_detects_original_assessment_mutation():
    assessment = {"risk_assessment": {"overall_risk_score": 55}, "feasibility": {"feasibility_score": 60},
                  "success_prediction": {"success_probability": 52}}
    state = _base(WhatIfOutput(answer="No changes.", status="complete"), "what_if",
                  original_project_context={"runway_months": 12, "target_launch_months": 6},
                  original_assessment=assessment)
    state["assessment"] = {"risk_assessment": {"overall_risk_score": 1}}
    assert guard_node(state)["agent_status"] == "error"


def test_guard_keeps_agent_failures_as_controlled_errors():
    result = guard_node({"agent_status": "error", "agent_output": None, "errors": ["Research unavailable"]})
    assert result["agent_status"] == "error"
    assert result["final_response"] == {"status": "error", "error": "Research unavailable"}


def test_graph_routes_all_agents_through_guard(monkeypatch):
    import importlib
    from services.milestone3_agents.shared import ResearchOutput
    research_module = importlib.import_module("services.milestone3_agents.research_agent")

    monkeypatch.setattr(research_module, "research_agent", lambda *_: ResearchOutput(
        answer="No sourced facts.", missing_information=["Relevant research"],
        limitations=["No supporting evidence."], status="insufficient_information"))
    finance = build_agent_graph().invoke({"question": "Will my money last until launch?", "project_context": {}})
    research = build_agent_graph().invoke({"question": "What regulations apply?", "project_context": {}})
    what_if = build_agent_graph().invoke({"question": "What if we enter a new market?", "project_context": {},
                                          "assessment": {"risk_assessment": {}, "feasibility": {}, "success_prediction": {}}})
    assert finance["validation_status"] == "valid"
    assert research["validation_status"] == "valid"
    assert what_if["validation_status"] == "valid"

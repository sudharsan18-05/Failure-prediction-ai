import importlib

finance_module = importlib.import_module("services.milestone3_agents.finance_agent")
from services.milestone3_agents import build_agent_graph
from services.milestone3_agents.finance_agent import finance_agent
from services.milestone3_agents.shared import FinanceOutput


def test_finance_calculates_runway_to_launch_shortfall_and_surplus():
    output = finance_agent("Will my money last until launch?", {
        "runway_months": 4, "target_launch_months": 7,
    })
    assert output.calculation_results["runway_shortfall_months"] == 3
    assert output.calculation_results["runway_surplus_months"] == 0
    assert output.missing_inputs == []


def test_finance_does_not_use_budget_as_available_cash_or_invent_burn():
    output = finance_agent("How much additional funding do I need?", {
        "budget": 10000, "budget_currency": "USD", "budget_status": "Amount",
    })
    assert output.calculation_results == {}
    assert "secured_funding" in output.missing_inputs
    assert "monthly_burn" in output.missing_inputs


def test_missing_financial_inputs_are_not_treated_as_zero():
    output = finance_agent("Will my money last until launch?", {})
    assert output.calculation_results == {}
    assert {"runway_months", "target_launch_months"} <= set(output.missing_inputs)


def test_break_even_is_unavailable_without_price_and_cost_inputs():
    output = finance_agent("What is my break-even point?", {"budget": 5000})
    assert output.calculation_results == {}
    assert {"unit_price", "variable_cost_per_unit", "fixed_monthly_costs"} <= set(output.missing_inputs)


def test_finance_node_handles_invalid_context_in_controlled_way():
    result = finance_agent("Will my money last until launch?", {"runway_months": "unknown"})
    assert isinstance(result, FinanceOutput)
    assert "runway_months" in result.missing_inputs


def test_graph_handles_finance_agent_failure(monkeypatch):
    monkeypatch.setattr(finance_module, "finance_agent", lambda *_: (_ for _ in ()).throw(ValueError()))
    result = build_agent_graph().invoke({"question": "Will my money last until launch?", "project_id": 1,
                                         "project_context": {}})
    assert result["agent_status"] == "error"
    assert result["errors"] == ["Finance calculation could not be completed."]


def test_graph_executes_finance_agent_end_to_end():
    result = build_agent_graph().invoke({
        "question": "Will my money last until launch?", "project_id": 1,
        "project_context": {"runway_months": 12, "target_launch_months": 6},
    })
    assert result["selected_agent"] == "finance"
    assert result["agent_status"] == "complete"
    assert result["agent_output"].calculation_results["runway_surplus_months"] == 6

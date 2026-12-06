from typing import Any

from services.milestone3_agents.shared import AgentState, FinanceOutput


def finance_agent(question: str, project_context: dict[str, Any]) -> FinanceOutput:
    results: dict[str, Any] = {}
    table: list[dict[str, Any]] = []
    missing: list[str] = []
    limitations: list[str] = []

    def number(name: str) -> float | None:
        value = project_context.get(name)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
            if name not in missing:
                missing.append(name)
            return None
        return float(value)

    text = question.casefold()
    asks_break_even = "break-even" in text or "break even" in text
    asks_funding = "funding" in text or "additional money" in text
    asks_runway = not asks_break_even and not asks_funding
    launch = None
    if asks_runway:
        runway = number("runway_months")
        launch = number("target_launch_months")
    else:
        runway = None
    if asks_runway and runway is not None and launch is not None:
        shortfall, surplus = max(0, launch - runway), max(0, runway - launch)
        results.update(runway_months=runway, target_launch_months=launch,
                       runway_shortfall_months=shortfall, runway_surplus_months=surplus)
        table.extend([
            {"input": "Available runway", "value": runway, "unit": "months"},
            {"input": "Time until target launch", "value": launch, "unit": "months"},
            {"result": "Runway shortfall", "value": shortfall, "unit": "months"},
            {"result": "Runway surplus", "value": surplus, "unit": "months"},
        ])
    elif asks_runway:
        limitations.append("Runway versus launch cannot be compared without both runway_months and target_launch_months.")

    if asks_funding:
        funding, burn, launch = number("secured_funding"), number("monthly_burn"), number("target_launch_months")
    else:
        funding = burn = None
    if asks_funding and funding is not None and burn is not None and launch is not None:
        gap = max(0, burn * launch - funding)
        results.update(funding_gap=gap, funding_currency=project_context.get("funding_currency"))
        table.append({"result": "Funding gap", "value": gap, "unit": project_context.get("funding_currency")})
    elif asks_funding:
        missing.extend(name for name, value in (("secured_funding", funding), ("monthly_burn", burn))
                       if value is None and name not in missing)
        if launch is None and "target_launch_months" not in missing:
            missing.append("target_launch_months")

    if asks_break_even:
        price, variable_cost, fixed_cost = (number(name) for name in
            ("unit_price", "variable_cost_per_unit", "fixed_monthly_costs"))
    else:
        price = variable_cost = fixed_cost = None
    if asks_break_even and price is not None and variable_cost is not None and fixed_cost is not None:
        margin = price - variable_cost
        if margin > 0:
            results["break_even_units_per_month"] = fixed_cost / margin
            table.append({"result": "Break-even volume", "value": fixed_cost / margin, "unit": "units/month"})
        else:
            limitations.append("Break-even volume is undefined because unit contribution margin is not positive.")
    elif asks_break_even:
        missing.extend(name for name, value in (("unit_price", price), ("variable_cost_per_unit", variable_cost),
                                                  ("fixed_monthly_costs", fixed_cost))
                       if value is None and name not in missing)

    missing = list(dict.fromkeys(missing))
    if results:
        answer = ("Available runway covers the target launch period."
                  if results.get("runway_shortfall_months", 0) == 0
                  else "Available runway is shorter than the target launch period.")
    else:
        answer = "The requested financial calculation cannot be supported by the supplied inputs."
    if missing:
        limitations.append("Budget is not treated as secured funding; monthly burn, costs, and launch timing are not inferred.")
    return FinanceOutput(answer=answer, calculation_results=results, calculation_table=table,
                         missing_inputs=missing, limitations=list(dict.fromkeys(limitations)))


def finance_node(state: AgentState) -> AgentState:
    try:
        output = finance_agent(state.get("question", ""), state.get("project_context") or {})
        return {"agent_output": output, "agent_status": "complete", "errors": []}
    except Exception:
        return {"agent_output": None, "agent_status": "error",
                "errors": ["Finance calculation could not be completed."]}

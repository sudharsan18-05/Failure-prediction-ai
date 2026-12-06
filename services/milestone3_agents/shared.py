from copy import deepcopy
from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

from services.feasibility import (
    calculate_feasibility_v2,
    calculate_risk_v2,
    calculate_success_prediction,
)


class FinanceOutput(BaseModel):
    answer: str
    calculation_results: dict[str, Any] = Field(default_factory=dict)
    calculation_table: list[dict[str, Any]] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ResearchClaim(BaseModel):
    claim: str
    source_ids: list[str] = Field(default_factory=list)


class ResearchSource(BaseModel):
    source_id: str
    title: str
    publisher: str | None = None
    url: str
    accessed_at: str | None = None
    supporting_excerpt: str | None = None


class ResearchOutput(BaseModel):
    answer: str
    claims: list[ResearchClaim] = Field(default_factory=list)
    sources_used: list[ResearchSource] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    status: Literal[
        "complete",
        "ungrounded",
        "partial",
        "insufficient_information",
        "error",
    ]


class WhatIfOutput(BaseModel):
    answer: str
    applied_modifications: dict[str, Any] = Field(default_factory=dict)
    before_scores: dict[str, int | None] = Field(default_factory=dict)
    after_scores: dict[str, int | None] = Field(default_factory=dict)
    changed_metrics: list[str] = Field(default_factory=list)
    missing_inputs: list[str] = Field(default_factory=list)
    explanations: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    status: Literal[
        "complete",
        "partial",
        "insufficient_information",
        "error",
    ] = "insufficient_information"


class AgentState(TypedDict, total=False):
    question: str
    project_id: int
    project_context: dict[str, Any]
    market_analysis: dict[str, Any] | None
    assessment: dict[str, Any] | None
    selected_agent: Literal["finance", "research", "what_if"] | None
    scenario_modifications: dict[str, Any]
    agent_output: FinanceOutput | ResearchOutput | WhatIfOutput | None
    agent_status: Literal["pending", "ambiguous", "complete", "error"]
    validation_status: str
    final_response: dict[str, Any] | None
    errors: list[str]
    limitations: list[str]
    original_project_context: dict[str, Any]
    original_assessment: Any


def load_context(state: AgentState) -> AgentState:
    """Copy caller-supplied context without performing I/O."""
    project = state.get("project_context") or {}

    if not isinstance(project, dict):
        raise TypeError("project_context must be a mapping")

    project_copy = deepcopy(project)
    assessment_copy = deepcopy(state.get("assessment"))

    return {
        "question": state.get("question", ""),
        "project_id": state.get("project_id", 0),
        "project_context": project_copy,
        "market_analysis": deepcopy(state.get("market_analysis")),
        "assessment": assessment_copy,
        "original_project_context": deepcopy(project_copy),
        "original_assessment": deepcopy(assessment_copy),
        "scenario_modifications": deepcopy(
            state.get("scenario_modifications") or {}
        ),
        "agent_output": None,
        "agent_status": "ambiguous",
        "errors": [],
        "limitations": [],
    }


def route_question(
    question: str,
) -> Literal["finance", "research", "what_if", "ambiguous"]:
    text = question.casefold()

    hypothetical = any(
        term in text
        for term in (
            "what if",
            "what-if",
            "scenario",
            "if i add",
            "if i increase",
            "if i extend",
        )
    )

    finance = any(
        term in text
        for term in (
            "money last",
            "runway",
            "funding",
            "break-even",
            "break even",
            "launch cost",
        )
    )

    research = any(
        term in text
        for term in (
            "regulation",
            "regulations",
            "competitor",
            "competitors",
            "market trend",
            "market trends",
            "latest market",
            "industry facts",
        )
    )

    if hypothetical:
        return "what_if"

    if finance == research:
        return "ambiguous"

    return "finance" if finance else "research"


def router_node(state: AgentState) -> AgentState:
    selected = route_question(state.get("question", ""))

    if selected == "ambiguous":
        return {
            "selected_agent": None,
            "agent_status": "ambiguous",
        }

    return {
        "selected_agent": selected,
        "agent_status": "pending",
    }


def _as_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")

    return value if isinstance(value, dict) else {}


def _score_pair(
    project: dict[str, Any],
    market: dict[str, Any] | None,
) -> dict[str, int | None]:
    risk = calculate_risk_v2(project, market)
    feasibility = calculate_feasibility_v2(project, market)
    prediction = calculate_success_prediction(risk, feasibility)

    return {
        "overall_risk_score": risk.overall_risk_score,
        "feasibility_score": feasibility.feasibility_score,
        "success_probability": prediction.success_probability,
    }


def _validate_finance(
    output: FinanceOutput,
    state: AgentState,
) -> None:
    if not output.answer.strip():
        raise ValueError("Finance answer is empty")

    values = output.calculation_results
    context = state.get("project_context") or {}
    question = state.get("question", "").casefold()

    if values:
        if (
            "runway_shortfall_months" in values
            or "runway_surplus_months" in values
        ):
            runway = values.get("runway_months")
            launch = values.get("target_launch_months")

            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value < 0
                for value in (runway, launch)
            ):
                raise ValueError("Runway results lack numeric inputs")

            if (
                runway != context.get("runway_months")
                or launch != context.get("target_launch_months")
            ):
                raise ValueError(
                    "Runway inputs do not match project context"
                )

            if (
                values["runway_shortfall_months"]
                != max(0, launch - runway)
                or values["runway_surplus_months"]
                != max(0, runway - launch)
            ):
                raise ValueError("Runway results are inconsistent")

        if "funding_gap" in values:
            inputs = [
                context.get(key)
                for key in (
                    "secured_funding",
                    "monthly_burn",
                    "target_launch_months",
                )
            ]

            if any(
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value < 0
                for value in inputs
            ):
                raise ValueError("Funding gap lacks required inputs")

            expected = max(0, inputs[1] * inputs[2] - inputs[0])

            if values["funding_gap"] != expected:
                raise ValueError("Funding gap is inconsistent")

        if "break_even_units_per_month" in values:
            price, variable, fixed = (
                context.get(key)
                for key in (
                    "unit_price",
                    "variable_cost_per_unit",
                    "fixed_monthly_costs",
                )
            )

            if (
                any(
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or value < 0
                    for value in (price, variable, fixed)
                )
                or price <= variable
            ):
                raise ValueError(
                    "Break-even result lacks valid price and cost inputs"
                )

            if (
                values["break_even_units_per_month"]
                != fixed / (price - variable)
            ):
                raise ValueError("Break-even result is inconsistent")

        table_results = {
            row.get("result"): row.get("value")
            for row in output.calculation_table
            if isinstance(row, dict)
        }

        for key, label in (
            ("runway_shortfall_months", "Runway shortfall"),
            ("runway_surplus_months", "Runway surplus"),
            ("funding_gap", "Funding gap"),
            ("break_even_units_per_month", "Break-even volume"),
        ):
            if key in values and table_results.get(label) != values[key]:
                raise ValueError(
                    f"Finance calculation table does not match {key}"
                )

        if "runway_shortfall_months" in values:
            answer = output.answer.casefold()
            consistent = (
                "shorter" in answer
                if values["runway_shortfall_months"]
                else "covers" in answer
            )

            if not consistent:
                raise ValueError(
                    "Finance explanation conflicts with runway results"
                )

    elif not output.missing_inputs or not output.limitations:
        raise ValueError(
            "Unsupported Finance calculation must disclose "
            "missing inputs and limitations"
        )

    # Check only inputs that are actually missing or invalid.
    if ("runway" in question or "money last" in question) and not values:
        required_missing = set()

        for name in ("runway_months", "target_launch_months"):
            value = context.get(name)

            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value < 0
            ):
                required_missing.add(name)

        if not required_missing:
            raise ValueError("Available runway inputs were not used")

        if not required_missing <= set(output.missing_inputs):
            raise ValueError(
                "Unavailable runway calculation must disclose missing inputs"
            )

    requested = (
        (
            "funding" in question,
            {
                "secured_funding",
                "monthly_burn",
                "target_launch_months",
            },
        ),
        (
            "break-even" in question or "break even" in question,
            {
                "unit_price",
                "variable_cost_per_unit",
                "fixed_monthly_costs",
            },
        ),
    )

    for is_requested, inputs in requested:
        calculation_key = (
            "funding_gap"
            if "secured_funding" in inputs
            else "break_even_units_per_month"
        )

        if (
            is_requested
            and calculation_key not in values
            and not inputs <= set(output.missing_inputs)
        ):
            raise ValueError(
                "Unsupported Finance calculation must list every required input"
            )


def _validate_research(
    output: ResearchOutput,
    state: AgentState,
) -> None:
    if not output.answer.strip():
        raise ValueError("Research answer is empty")

    if output.status == "error":
        raise ValueError("Research agent reported an execution error")

    sources = {
        source.source_id: source
        for source in output.sources_used
    }

    for claim in output.claims:
        if not claim.claim.strip() or not claim.source_ids:
            raise ValueError(
                "Research claims require supporting source references"
            )

        for source_id in claim.source_ids:
            source = sources.get(source_id)

            if (
                source is None
                or not (source.supporting_excerpt or "").strip()
            ):
                raise ValueError(
                    f"Research claim references unsupported source {source_id}"
                )

        if claim.claim not in output.answer:
            raise ValueError("Research answer omits a cited claim")

    if output.status == "complete" and not output.claims:
        raise ValueError(
            "Complete Research output requires at least one sourced claim"
        )

    if output.status == "ungrounded":
        if output.claims or output.sources_used:
            raise ValueError("Ungrounded Research output cannot include claims or sources")
        if not output.limitations:
            raise ValueError("Ungrounded Research output must disclose its limitation")

    if (
        output.status in {"partial", "insufficient_information"}
        and not output.missing_information
        and not output.limitations
    ):
        raise ValueError(
            "Insufficient Research output must disclose "
            "missing information or limitations"
        )


def _validate_what_if(
    output: WhatIfOutput,
    state: AgentState,
) -> None:
    if not output.answer.strip():
        raise ValueError("What-If answer is empty")

    allowed = {
        "budget",
        "runway_months",
        "target_launch_months",
        "team_size",
        "team_roles_covered",
        "founder_commitment",
    }

    if set(output.applied_modifications) - allowed:
        raise ValueError(
            "What-If contains unsupported project modifications"
        )

    from services.milestone3_agents.what_if_agent import _extract_changes

    expected_changes, _, _ = _extract_changes(
        state.get("question", ""),
        state.get("project_context") or {},
    )

    if output.applied_modifications != expected_changes:
        raise ValueError(
            "What-If modifications do not match "
            "the supported question interpretation"
        )

    if output.status == "error":
        raise ValueError("What-If agent reported an execution error")

    before = output.before_scores
    after = output.after_scores

    required = {
        "overall_risk_score",
        "feasibility_score",
        "success_probability",
    }

    if set(before) != required or set(after) != required:
        raise ValueError("What-If score fields are incomplete")

    for score in (*before.values(), *after.values()):
        if score is not None and (
            isinstance(score, bool)
            or not isinstance(score, int)
        ):
            raise ValueError("What-If score is invalid")

    assessment = _as_dict(state.get("assessment"))

    if assessment:
        expected_before = {
            "overall_risk_score": (
                assessment.get("risk_assessment") or {}
            ).get("overall_risk_score"),
            "feasibility_score": (
                assessment.get("feasibility") or {}
            ).get("feasibility_score"),
            "success_probability": (
                assessment.get("success_prediction") or {}
            ).get("success_probability"),
        }

        if before != expected_before:
            raise ValueError(
                "What-If before-scores differ from AssessmentV2"
            )

    project = deepcopy(state.get("project_context") or {})
    project.update(output.applied_modifications)

    expected_after = _score_pair(
        project,
        state.get("market_analysis"),
    )

    scoring_fields = {
        "runway_months",
        "target_launch_months",
        "team_size",
        "team_roles_covered",
        "founder_commitment",
    }

    if (
        scoring_fields.intersection(output.applied_modifications)
        and after != expected_after
    ):
        raise ValueError(
            "What-If after-scores do not match deterministic scoring"
        )

    expected_changed = [
        key
        for key, value in after.items()
        if before.get(key) is not None and value != before[key]
    ]

    if output.changed_metrics != expected_changed:
        raise ValueError(
            "What-If changed_metrics do not match score comparison"
        )

    if expected_changed and not output.explanations:
        raise ValueError("What-If score changes require explanations")

    if (
        output.status in {"partial", "insufficient_information"}
        and not (output.missing_inputs or output.limitations)
    ):
        raise ValueError(
            "Incomplete What-If result must disclose "
            "missing inputs or limitations"
        )


def guard_node(state: AgentState) -> AgentState:
    """Validate agent results and fail closed without retrying."""
    if (
        state.get("agent_status") == "error"
        or state.get("agent_output") is None
    ):
        error = (
            state.get("errors")
            or ["Agent did not produce a valid result."]
        )[0]

        return {
            "agent_status": "error",
            "validation_status": "invalid",
            "agent_output": None,
            "errors": [error],
            "final_response": {
                "status": "error",
                "error": error,
            },
        }

    try:
        selected = state.get("selected_agent")

        models = {
            "finance": FinanceOutput,
            "research": ResearchOutput,
            "what_if": WhatIfOutput,
        }

        if selected not in models:
            raise ValueError("No selected agent contract")

        output = models[selected].model_validate(
            state["agent_output"]
        )

        if selected == "finance":
            _validate_finance(output, state)

        elif selected == "research":
            _validate_research(output, state)

        else:
            original_project = state.get("original_project_context")
            original_assessment = state.get("original_assessment")

            if (
                original_project is not None
                and original_project != state.get("project_context")
            ):
                raise ValueError("Original project context was modified")

            if (
                original_assessment is not None
                and original_assessment != state.get("assessment")
            ):
                raise ValueError("Original assessment was modified")

            _validate_what_if(output, state)

        return {
            "agent_output": output,
            "agent_status": "complete",
            "validation_status": "valid",
            "final_response": output.model_dump(mode="json"),
        }

    except Exception as exc:
        error = f"Agent output validation failed: {exc}"

        return {
            "agent_output": None,
            "agent_status": "error",
            "validation_status": "invalid",
            "errors": [error],
            "final_response": {
                "status": "error",
                "error": error,
            },
        }

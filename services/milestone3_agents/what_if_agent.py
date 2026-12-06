import re
from copy import deepcopy
from typing import Any

from services.feasibility import calculate_feasibility_v2, calculate_risk_v2, calculate_success_prediction
from services.milestone3_agents.shared import AgentState, WhatIfOutput


_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}


def _number(text: str) -> int | None:
    match = re.search(r"\b(\d+|one|two|three|four|five)\b", text.casefold())
    return (int(match.group(1)) if match.group(1).isdigit() else _NUMBER_WORDS[match.group(1)]) if match else None


def _extract_changes(question: str, project: dict[str, Any]) -> tuple[dict[str, Any], list[str], list[str]]:
    text = question.casefold()
    changes, missing, limitations = {}, [], []
    if "budget" in text:
        amount = _number(text)
        if amount is None:
            missing.append("A numeric budget change")
        elif re.search(r"\bto\s+", text):
            changes["budget"] = amount
        elif re.search(r"\bby\s+", text) and isinstance(project.get("budget"), (int, float)):
            changes["budget"] = project["budget"] + amount
        else:
            missing.append("Current budget for an increase-by scenario")
        limitations.append("Budget is not used by the deterministic risk or feasibility formulas, so changing it alone does not change scores.")
    elif "runway" in text:
        amount = _number(text)
        current = project.get("runway_months")
        if amount is None:
            missing.append("A numeric runway change")
        elif re.search(r"\bto\s+", text):
            changes["runway_months"] = amount
        elif re.search(r"\bby\s+", text) and isinstance(current, int) and not isinstance(current, bool):
            changes["runway_months"] = current + amount
        else:
            missing.append("Current runway for an extend-by scenario")
    elif any(word in text for word in ("hire", "add", "engineer", "team")):
        amount = _number(text)
        current = project.get("team_size")
        if amount is None:
            missing.append("A numeric team-size change")
        elif isinstance(current, int) and not isinstance(current, bool):
            changes["team_size"] = current + amount
            limitations.append("Team-size scoring is only a headcount proxy; adding engineers does not establish role coverage, skills, or experience.")
        else:
            missing.append("team_size baseline")
    elif "market" in text or "geograph" in text:
        missing.append("Specific supported market/geography change")
        limitations.append("Market entry is not represented as a scoring input; market risk requires sourced MarketAnalysisV2 evidence.")
    else:
        missing.append("Recognized numeric scenario change")
        limitations.append("The requested hypothetical change could not be mapped to a supported Project scoring input.")
    return changes, missing, limitations


def _score_pair(project: dict[str, Any], market: dict[str, Any] | None) -> tuple[dict[str, int | None], Any, Any, list[str]]:
    risk = calculate_risk_v2(project, market)
    feasibility = calculate_feasibility_v2(project, market)
    prediction = calculate_success_prediction(risk, feasibility)
    missing = [name for category in risk.categories.values() for name in category.missing_information]
    missing.extend(name for metric in feasibility.assessment_metrics.values() for name in metric.missing_information)
    return ({"overall_risk_score": risk.overall_risk_score,
             "feasibility_score": feasibility.feasibility_score,
             "success_probability": prediction.success_probability}, risk, feasibility, missing)


def what_if_agent(question: str, project_context: dict[str, Any], market_analysis: dict[str, Any] | None,
                  assessment: dict[str, Any] | None) -> WhatIfOutput:
    project = deepcopy(project_context)
    if hasattr(assessment, "model_dump"):
        assessment = assessment.model_dump(mode="json")
    original = deepcopy(project)
    changes, missing, limitations = _extract_changes(question, project)
    project.update(changes)

    saved_scores = {}
    if isinstance(assessment, dict):
        saved_scores = {
            "overall_risk_score": (assessment.get("risk_assessment") or {}).get("overall_risk_score"),
            "feasibility_score": (assessment.get("feasibility") or {}).get("feasibility_score"),
            "success_probability": (assessment.get("success_prediction") or {}).get("success_probability"),
        }
    else:
        missing.append("AssessmentV2 baseline")
        limitations.append("Original before-scores are unavailable without the supplied AssessmentV2.")

    calculated_after, _, _, score_missing = _score_pair(project, market_analysis)
    if saved_scores:
        before = saved_scores
    else:
        before, _, _, original_missing = _score_pair(original, market_analysis)
        missing.extend(original_missing)
    scoring_inputs = {"runway_months", "target_launch_months", "team_size", "team_roles_covered", "founder_commitment"}
    after = calculated_after if scoring_inputs.intersection(changes) else before.copy()
    changed = [key for key, value in after.items() if before.get(key) is not None and value != before[key]]
    reasons = []
    if "runway_months" in changes:
        reasons.append("Runway affects the runway-to-launch factors used by financial risk and feasibility.")
    if "team_size" in changes:
        reasons.append("Team size affects execution-risk and team-capability proxy factors.")
    if "budget" in changes:
        reasons.append("Budget does not affect the existing scoring inputs.")
    limitations.extend(reasons)
    missing.extend(score_missing)
    if not isinstance(assessment, dict):
        status = "insufficient_information"
    elif missing or any(value is None for value in after.values()):
        status = "partial"
    else:
        status = "complete"
    if changed:
        answer = "Hypothetical scoring changed: " + ", ".join(
            f"{name} {before[name]} → {after[name]}" for name in changed
        ) + "."
    elif changes:
        answer = "The scenario was calculated, but it does not change the available aggregate scores."
    else:
        answer = "No supported score change can be calculated for this scenario."
    if original != project_context:
        raise RuntimeError("Scenario isolation failed")
    return WhatIfOutput(answer=answer, applied_modifications=changes, before_scores=before,
                        after_scores=after, changed_metrics=changed, missing_inputs=list(dict.fromkeys(missing)),
                        explanations=reasons, limitations=list(dict.fromkeys(limitations)), status=status)


def what_if_node(state: AgentState) -> AgentState:
    try:
        output = what_if_agent(state.get("question", ""), state.get("project_context") or {},
                               state.get("market_analysis"), state.get("assessment"))
        return {"agent_output": output, "agent_status": "complete", "errors": []}
    except Exception:
        return {"agent_output": None, "agent_status": "error", "errors": ["What-If calculation could not be completed."]}

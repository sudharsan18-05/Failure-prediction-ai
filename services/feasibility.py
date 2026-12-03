from models import Project
from schemas import FeasibilityAssessment, RiskAssessment
from services.ai_models import (
    FeasibilityMetric, FeasibilityV2, RiskAssessmentV2, RiskCategory,
    SuccessPrediction,
)


_UNKNOWN = {None, "", "unknown", "n/a", "not known yet", "not decided"}


def _missing(project: Project) -> list[str]:
    fields = (
        "description", "problem_being_solved", "proposed_solution", "industry",
        "target_customers", "target_audience_description", "geographic_scope",
        "business_model", "budget_status", "runway_status",
    )
    missing = [
        name for name in fields
        if getattr(project, name, None) is None
        or str(getattr(project, name, "")).strip().lower() in _UNKNOWN
    ]
    if getattr(project, "competitors_status", "unknown") == "unknown":
        missing.append("known_competitors")
    if getattr(project, "budget_status", None) == "Amount" and (
        getattr(project, "budget", None) is None
        or not getattr(project, "budget_currency", None)
    ):
        missing.extend(name for name in ("budget", "budget_currency") if name not in missing)
    if getattr(project, "runway_status", None) == "Enter months" and getattr(project, "runway_months", None) is None:
        missing.append("runway_months")
    return missing


def assess_risk(project: Project, market_analysis: dict | None) -> RiskAssessment:
    missing = _missing(project)
    if not isinstance(market_analysis, dict):
        missing.append("market_analysis")
    else:
        competition = market_analysis.get("competitor_analysis") or {}
        if competition.get("status") == "insufficient":
            missing.append("verified_competitor_evidence")
    factors = [f"Insufficient structured evidence: {name}" for name in dict.fromkeys(missing)]
    return RiskAssessment(
        score=None,
        level="unknown",
        factors=factors,
        explanation="A numerical risk score cannot be supported by the available structured evidence.",
    )


def assess_feasibility(project: Project, market_analysis: dict | None) -> FeasibilityAssessment:
    missing = _missing(project)
    if not isinstance(market_analysis, dict):
        missing.append("market_analysis")
    constraints = [f"Insufficient information: {name}" for name in dict.fromkeys(missing)]
    return FeasibilityAssessment(
        score=None,
        verdict="insufficient_information",
        explanation="Feasibility cannot be scored reliably from the information currently collected.",
        constraints=constraints,
    )


RISK_WEIGHTS = {"financial": 25, "market": 25, "technical": 20, "operational": 15, "execution": 15}
FEASIBILITY_WEIGHTS = {"financial_sustainability": 30, "team_capability": 25, "competitive_advantage": 25, "resource_availability": 20}


def _round_score(value):
    return int(value + 0.5)


def _get(obj, key, default=None):
    return obj.get(key, default) if isinstance(obj, dict) else getattr(obj, key, default)


def _map_level(level, inverse=False):
    values = {"low": 20, "medium": 50, "high": 80}
    if inverse:
        values = {"low": 80, "medium": 50, "high": 20}
    return values.get(level)


def _signal_value(signal, inverse=False):
    if not isinstance(signal, dict):
        return None
    if signal.get("evidence_status") not in {"source_verified", "user_provided", "estimate"}:
        return None
    if signal.get("evidence_status") == "source_verified" and not signal.get("source_ids"):
        return None
    return _map_level(signal.get("level"), inverse)


def _runway_missing(project):
    missing = []
    runway = _get(project, "runway_months")
    launch = _get(project, "target_launch_months")
    if isinstance(runway, bool) or not isinstance(runway, int) or runway <= 0:
        missing.append("runway_months")
    if isinstance(launch, bool) or not isinstance(launch, int) or launch <= 0:
        missing.append("target_launch_months")
    return missing


def _runway_factor(project):
    if _runway_missing(project):
        return None
    runway = _get(project, "runway_months")
    launch = _get(project, "target_launch_months")
    ratio = runway / launch
    if ratio >= 2:
        return 25
    if ratio >= 1:
        return 45
    if ratio >= 0.5:
        return 70
    return 90


def _risk_level(score):
    if score is None:
        return "unknown"
    return "low" if score <= 34 else "moderate" if score <= 59 else "high" if score <= 79 else "critical"


def _feasibility_level(score):
    if score is None:
        return "unknown"
    return "high_feasibility" if score >= 75 else "feasible_with_minor_adjustments" if score >= 55 else "moderate_feasibility" if score >= 35 else "low_feasibility"


def _risk_category(factors, expected, missing):
    scored = [(label, score, refs or []) for label, score, refs in factors if score is not None]
    score = _round_score(sum(item[1] for item in scored) / len(scored)) if scored else None
    status = "insufficient_information" if score is None else "assessed" if len(scored) == expected and not missing else "partially_assessed"
    refs = list(dict.fromkeys(ref for _, _, item_refs in scored for ref in item_refs))
    key_factors = [label for label, _, _ in scored]
    return RiskCategory(
        score=score, status=status, risk_level=_risk_level(score),
        explanation=("Deterministic rubric from available inputs; partial evidence is disclosed." if score is not None else "Insufficient evidence for a numeric category score."),
        key_factors=key_factors, evidence_refs=refs, missing_information=missing,
    )


def _metric(factors, missing, proxy_note=None):
    scored = [(score, refs or []) for score, refs in factors if score is not None]
    score = _round_score(sum(item[0] for item in scored) / len(scored)) if scored else None
    status = "insufficient_information" if score is None else "assessed" if not missing and not proxy_note else "partially_assessed"
    refs = list(dict.fromkeys(ref for _, item_refs in scored for ref in item_refs))
    explanation = "Deterministic rubric from available inputs."
    if proxy_note:
        explanation += " " + proxy_note
    if score is None:
        explanation = "Insufficient evidence for a numeric metric score."
    return FeasibilityMetric(score=score, status=status, explanation=explanation,
                             evidence_refs=refs, missing_information=missing)


def _weighted_aggregate(categories, weights, min_count, min_coverage):
    available = [(key, item.score, weights[key]) for key, item in categories.items() if item.score is not None]
    excluded = [key for key, item in categories.items() if item.score is None]
    coverage = sum(weight for _, _, weight in available)
    pct = round(coverage, 2)
    if len(available) < min_count or coverage < min_coverage:
        return None, pct, excluded
    score = _round_score(sum(value * weight for _, value, weight in available) / coverage)
    return score, pct, excluded


def calculate_risk_v2(project, market_analysis: dict | None) -> RiskAssessmentV2:
    compatible = market_analysis if isinstance(market_analysis, dict) and market_analysis.get("schema_version") == "2.0" else {}
    competitors = compatible.get("competitor_analysis") or {}
    market = compatible.get("market_analysis") or {}
    signals = compatible.get("domain_signals") or {}
    missing_global = [] if compatible else ["compatible MarketAnalysisV2"]

    runway = _runway_factor(project)
    financial_missing = []
    financial_missing.extend(_runway_missing(project))
    financial_missing.append("secured funding / operating-cost evidence")
    financial = _risk_category([("Runway compared with target launch (proxy)", runway, [])], 1, financial_missing)

    market_factors = []
    saturation = competitors.get("saturation_level")
    saturation_map = {"low": 20, "moderate": 45, "high": 70, "oversaturated": 90}
    verified_competitors = [item for item in competitors.get("competitors", [])
                            if item.get("verification_status") == "verified" and item.get("source_ids")]
    competitor_refs = list(dict.fromkeys(ref for item in verified_competitors for ref in item.get("source_ids", [])))
    if saturation in saturation_map and competitors.get("status") in {"found", "partial"} and competitor_refs:
        refs = competitor_refs
        market_factors.append((f"Research saturation classification: {saturation}", saturation_map[saturation], refs))
    if _get(project, "competitors_status") == "none" and verified_competitors:
        market_factors.append(("Research found competitors despite user reporting none", 75, competitor_refs))
    direction = ((market.get("growth_trends") or {}).get("trend_direction"))
    direction_map = {"declining": 75, "stagnant": 60, "moderate_growth": 40, "high_growth": 25}
    if direction in direction_map:
        trend_refs = list(dict.fromkeys(ref for item in (market.get("growth_trends") or {}).get("yearly_series", []) for ref in item.get("source_ids", [])))
        if trend_refs:
            market_factors.append((f"Sourced growth direction: {direction}", direction_map[direction], trend_refs))
    market_missing = []
    if not any(factor[0].startswith("Research saturation") for factor in market_factors):
        market_missing.append("sourced market saturation evidence")
    if not any(factor[0].startswith("Sourced growth direction") for factor in market_factors):
        market_missing.append("sourced growth trend evidence")
    market_category = _risk_category(market_factors, 2, market_missing + missing_global)

    tech_signal = signals.get("technical_complexity") or {}
    tech_score = _signal_value(tech_signal)
    technical = _risk_category([("Milestone 1 technical complexity signal", tech_score, tech_signal.get("source_ids", []))], 1,
                               [] if tech_score is not None else ["Milestone 1 technical complexity evidence"])

    regulatory = signals.get("regulatory_exposure") or {}
    operations = signals.get("operational_complexity") or {}
    operational_factors = [
        ("Regulatory exposure signal", _signal_value(regulatory), regulatory.get("source_ids", [])),
        ("Operational complexity signal", _signal_value(operations), operations.get("source_ids", [])),
    ]
    operational = _risk_category(operational_factors, 2,
                                 [name for name, item in (("regulatory_exposure", regulatory), ("operational_complexity", operations)) if _signal_value(item) is None])

    stage_map = {"Idea": 80, "Prototype": 65, "MVP": 45, "Live": 30, "Revenue": 20}
    commitment_map = {"Full-time": 25, "Part-time": 55, "Student": 65}
    team_size = _get(project, "team_size")
    valid_team_size = isinstance(team_size, int) and not isinstance(team_size, bool) and team_size >= 1
    team_score = (75 if team_size == 1 else 55 if team_size == 2 else 40 if team_size <= 4 else 30) if valid_team_size else None
    clarity = signals.get("problem_clarity") or {}
    execution_factors = [
        ("Current project stage", stage_map.get(_get(project, "current_stage")), []),
        ("Founder commitment", commitment_map.get(_get(project, "founder_commitment")), []),
        ("Team-size continuity proxy", team_score, []),
        ("Problem clarity signal", _signal_value(clarity, inverse=True), clarity.get("source_ids", [])),
    ]
    execution_missing = [key for key, score in (("current_stage", stage_map.get(_get(project, "current_stage"))),
                                                ("founder_commitment", commitment_map.get(_get(project, "founder_commitment"))),
                                                ("team_size", team_score), ("problem_clarity signal", _signal_value(clarity, inverse=True))) if score is None]
    execution = _risk_category(execution_factors, 4, execution_missing)

    categories = {"financial": financial, "market": market_category, "technical": technical,
                  "operational": operational, "execution": execution}
    score, coverage, _ = _weighted_aggregate(categories, RISK_WEIGHTS, 3, 70)
    return RiskAssessmentV2(
        overall_risk_score=score, risk_level=_risk_level(score), categories=categories,
        key_risk_factors=list(dict.fromkeys(f for category in categories.values() for f in category.key_factors)),
        scoring_coverage_pct=coverage,
    )


def calculate_feasibility_v2(project, market_analysis: dict | None) -> FeasibilityV2:
    compatible = market_analysis if isinstance(market_analysis, dict) and market_analysis.get("schema_version") == "2.0" else {}
    competitor = compatible.get("competitor_analysis") or {}
    differentiation = competitor.get("differentiation_assessment") or {}
    runway_score = _runway_factor(project)
    # Invert runway risk proxy; it is not proof of secured funding or sustainability.
    financial_score = 100 - runway_score if runway_score is not None else None
    financial_missing = _runway_missing(project)
    financial_missing.append("secured funding, burn rate and costs")
    financial = _metric([(financial_score, [])], financial_missing,
                        "Runway versus launch is only a proxy; budget is not treated as secured cash.")

    size = _get(project, "team_size")
    roles = _get(project, "team_roles_covered")
    commitment = _get(project, "founder_commitment")
    team_factors = []
    missing_team = []
    if isinstance(size, int) and not isinstance(size, bool) and size >= 1:
        team_factors.append((min(100, size * 25), []))
    else:
        missing_team.append("team_size")
    valid_roles = {"Engineering", "Domain", "Sales/Marketing", "Operations"}
    if isinstance(roles, (list, tuple)) and roles:
        team_factors.append((_round_score(100 * len(set(roles) & valid_roles) / len(valid_roles)), []))
    else:
        missing_team.append("team_roles_covered")
    commitment_scores = {"Full-time": 90, "Part-time": 60, "Student": 45}
    if commitment in commitment_scores:
        team_factors.append((commitment_scores[commitment], []))
    else:
        missing_team.append("founder_commitment")
    team = _metric(team_factors, missing_team + ["skills and relevant experience not collected"], "Team size, role coverage and commitment are capacity proxies, not a skills assessment.")

    diff_scores = {"weak": 25, "moderate": 55, "strong": 80}
    diff_refs = differentiation.get("source_ids", [])
    competitive_value = diff_scores.get(differentiation.get("level")) if competitor.get("status") in {"found", "partial"} and diff_refs else None
    competitive = _metric([(competitive_value, diff_refs)], [] if competitive_value is not None else ["Evidence-backed differentiation with valid source references"])

    resource_factors = []
    missing_resources = []
    if runway_score is not None:
        resource_factors.append((100 - runway_score, []))
    else:
        missing_resources.extend(_runway_missing(project))
    if isinstance(roles, (list, tuple)) and roles:
        resource_factors.append((_round_score(100 * len(set(roles) & valid_roles) / len(valid_roles)), []))
    else:
        missing_resources.append("team_roles_covered")
    resource = _metric(resource_factors, missing_resources + ["resource requirements and secured funding not collected"], "Runway and role coverage are partial resource proxies; budget alone is not treated as available funding.")

    metrics = {"financial_sustainability": financial, "team_capability": team,
               "competitive_advantage": competitive, "resource_availability": resource}
    score, coverage, excluded = _weighted_aggregate(metrics, FEASIBILITY_WEIGHTS, 3, 75)
    return FeasibilityV2(
        feasibility_score=score, feasibility_level=_feasibility_level(score), assessment_metrics=metrics,
        scoring_coverage_pct=coverage,
        aggregation_note=f"Excluded metrics: {', '.join(excluded) or 'none'}; scoring coverage: {coverage:.0f}%." if score is not None else f"Aggregate unavailable; excluded metrics: {', '.join(excluded) or 'none'}; scoring coverage: {coverage:.0f}% (requires at least 3 metrics and 75%).",
    )


def calculate_success_prediction(risk: RiskAssessmentV2, feasibility: FeasibilityV2) -> SuccessPrediction:
    if risk.overall_risk_score is None or feasibility.feasibility_score is None:
        return SuccessPrediction(success_probability=None, label="unknown", coverage_status="insufficient_information",
                                 explanation="Risk and feasibility aggregates do not both meet their coverage requirements.")
    value = max(5, min(95, _round_score(0.5 * feasibility.feasibility_score + 0.5 * (100 - risk.overall_risk_score))))
    label = "low" if value <= 39 else "moderate" if value <= 69 else "high"
    coverage_status = "complete" if risk.scoring_coverage_pct == 100 and feasibility.scoring_coverage_pct == 100 else "partial"
    return SuccessPrediction(success_probability=value, label=label, coverage_status=coverage_status,
                             explanation="Heuristic index = 0.50 × feasibility + 0.50 × (100 − risk), clamped to 5–95; not calibrated to historical outcomes.")

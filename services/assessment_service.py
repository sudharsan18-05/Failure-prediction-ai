import logging
from datetime import datetime, timezone

from google.genai.errors import APIError
from sqlalchemy.orm import Session

from models import MarketAnalysis, Project, ProjectAssessment
from schemas import AssessmentResponse, AssessmentResult
from services.ai_models import AssessmentMetadata, AssessmentV2, MarketAnalysisV2
from services.feasibility import (
    assess_feasibility,
    assess_risk,
    calculate_feasibility_v2,
    calculate_risk_v2,
    calculate_success_prediction,
)
from services.swot import generate_swot, generate_swot_v2

logger = logging.getLogger(__name__)


def create_assessment(project: Project, db: Session) -> AssessmentResponse:
    stored = (
        db.query(MarketAnalysis)
        .filter(MarketAnalysis.project_id == project.id, MarketAnalysis.status == "complete")
        .order_by(MarketAnalysis.created_at.desc(), MarketAnalysis.id.desc())
        .first()
    )
    market_analysis = stored.analysis_json if stored and isinstance(stored.analysis_json, dict) else None

    risk = assess_risk(project, market_analysis)
    feasibility = assess_feasibility(project, market_analysis)
    swot = generate_swot(project, market_analysis)
    missing = list(dict.fromkeys(
        [factor.removeprefix("Insufficient structured evidence: ") for factor in risk.factors]
        + [constraint.removeprefix("Insufficient information: ") for constraint in feasibility.constraints]
    ))
    result = AssessmentResult(
        risk=risk,
        swot=swot,
        feasibility=feasibility,
        missing_information=missing,
        assumptions=[],
    )
    assessment = ProjectAssessment(
        project_id=project.id,
        risk_score=risk.score,
        risk_level=risk.level,
        risk_factors=[*risk.factors],
        risk_explanation=risk.explanation,
        swot_analysis=swot.model_dump(),
        feasibility_score=feasibility.score,
        feasibility_verdict=feasibility.verdict,
        feasibility_explanation=feasibility.explanation,
        feasibility_constraints=feasibility.constraints,
        missing_information=missing,
        assumptions=[],
    )
    db.add(assessment)
    try:
        db.commit()
        db.refresh(assessment)
    except Exception:
        db.rollback()
        logger.exception("Failed to save assessment for project %d", project.id)
        raise
    return AssessmentResponse(
        project_id=project.id,
        assessment_id=assessment.id,
        created_at=assessment.created_at,
        result=result,
    )


class MarketAnalysisPrerequisiteError(RuntimeError):
    """The latest market analysis is missing, failed, legacy, or incompatible."""


def build_assessment_v2(project: Project, market_analysis: dict | None) -> AssessmentV2:
    """Build V2 assessment from inputs already retrieved by the backend."""
    if not isinstance(market_analysis, dict):
        raise MarketAnalysisPrerequisiteError("A completed MarketAnalysisV2 is required.")
    try:
        market = MarketAnalysisV2.model_validate(market_analysis)
    except Exception as exc:
        raise MarketAnalysisPrerequisiteError("The latest MarketAnalysis is not compatible with schema version 2.0.") from exc
    market_data = market.model_dump(mode="json")
    risk = calculate_risk_v2(project, market_data)
    feasibility = calculate_feasibility_v2(project, market_data)
    prediction = calculate_success_prediction(risk, feasibility)
    try:
        swot = generate_swot_v2(project, market_data)
    except APIError as exc:
        if exc.code != 503:
            raise
        reason = "SWOT generation is temporarily unavailable (Gemini returned 503); the deterministic assessment is available without SWOT."
        swot = {
            "status": "unavailable",
            "strengths": [], "weaknesses": [], "opportunities": [], "threats": [],
            "limitation": reason,
        }
    missing = list(dict.fromkeys(
        item for category in risk.categories.values() for item in category.missing_information
    ))
    missing.extend(item for metric in feasibility.assessment_metrics.values() for item in metric.missing_information)
    missing = list(dict.fromkeys(missing + market.quality_metadata.missing_information))
    assumptions = list(dict.fromkeys(market.quality_metadata.assumptions + [
        "Runway relative to target launch is a timing proxy; burn rate and operating costs were not collected.",
        "Team size, role coverage, and founder commitment are capacity proxies, not evidence of skills or experience.",
        "Scores use the deterministic heuristic rubric v1.0 and are not calibrated against historical outcomes.",
    ]))
    coverage = "high" if risk.scoring_coverage_pct == 100 and feasibility.scoring_coverage_pct == 100 else "medium" if risk.overall_risk_score is not None and feasibility.feasibility_score is not None else "low"
    return AssessmentV2(
        project_id=project.id,
        generated_at=datetime.now(timezone.utc),
        risk_assessment=risk,
        feasibility=feasibility,
        success_prediction=prediction,
        swot_analysis=swot,
        missing_information=missing,
        assumptions=assumptions,
        limitations=list(dict.fromkeys(market.quality_metadata.research_limitations + ([swot["limitation"]] if swot.get("status") == "unavailable" else []))),
        assessment_metadata=AssessmentMetadata(
            market_analysis_schema_version=market.schema_version,
            evidence_coverage=coverage,
        ),
    )

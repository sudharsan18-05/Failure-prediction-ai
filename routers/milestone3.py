import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError
from sqlalchemy.orm import Session

from database import get_db
from models import (
    MarketAnalysis,
    Milestone3AIResult,
    Project,
    ProjectAssessmentV2,
)
from schemas_recommendations import MitigationResult, RecommendationResult
from services.ai_models import AssessmentV2
from services.mitigation_service import (
    MitigationServiceError,
    generate_mitigations,
)
from services.recommendation_service import (
    RecommendationServiceError,
    generate_recommendations,
)


router = APIRouter(
    prefix="/milestone3",
    tags=["Milestone 3"],
)
logger = logging.getLogger(__name__)


def build_project_data(project: Project) -> dict:
    return {
        "project_name": project.project_name,
        "project_type": project.project_type,
        "description": project.description,
        "problem_being_solved": project.problem_being_solved,
        "proposed_solution": project.proposed_solution,
        "industry": project.industry,
        "target_customers": project.target_customers,
        "target_audience_description": (
            project.target_audience_description
        ),
        "geographic_scope": project.geographic_scope,
        "location": project.location,
        "business_model": project.business_model,
        "budget": project.budget,
        "budget_currency": project.budget_currency,
        "budget_status": project.budget_status,
        "runway_months": project.runway_months,
        "runway_status": project.runway_status,
        "known_competitors": project.known_competitors or [],
        "competitors_status": project.competitors_status,
        "current_stage": project.current_stage,
        "team_size": project.team_size,
        "team_roles_covered": project.team_roles_covered,
        "founder_commitment": project.founder_commitment,
        "target_launch_months": project.target_launch_months,
    }


def build_assessment_data(
    assessment: ProjectAssessmentV2,
) -> dict:
    """Return the complete validated V2 result without flattening it."""
    if not isinstance(assessment.result_json, dict):
        raise ValueError(
            "The saved V2 assessment payload is not an object."
        )

    try:
        result = AssessmentV2.model_validate(assessment.result_json)
    except ValidationError as exc:
        raise ValueError(
            "The saved V2 assessment payload is invalid."
        ) from exc

    data = result.model_dump(mode="json")
    data["assessment_id"] = assessment.id
    data["created_at"] = (
        assessment.created_at.isoformat()
        if assessment.created_at is not None
        else None
    )
    return data


@router.post(
    "/projects/{project_id}/recommendations-mitigations",
)
def generate_project_ai_analysis(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    assessment = (
        db.query(ProjectAssessmentV2)
        .filter(
            ProjectAssessmentV2.project_id == project_id
        )
        .order_by(
            ProjectAssessmentV2.created_at.desc(),
            ProjectAssessmentV2.id.desc(),
        )
        .first()
    )

    if assessment is None:
        raise HTTPException(
            status_code=400,
            detail=(
                "No V2 assessment found. "
                f"Complete /v2/projects/{project_id}/assessment before "
                "generating Milestone 3 results."
            ),
        )

    # Load the market analysis linked to this V2 assessment.
    market_analysis = db.get(
        MarketAnalysis,
        assessment.market_analysis_id,
    )

    if (
        market_analysis is None
        or market_analysis.project_id != project_id
        or market_analysis.status != "complete"
        or not isinstance(market_analysis.analysis_json, dict)
        or market_analysis.analysis_json.get("schema_version") != "2.0"
        or market_analysis.analysis_json.get("project_id") != project_id
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "The assessment's linked V2 market analysis is unavailable "
                "or invalid. Generate a new market analysis and V2 assessment."
            ),
        )

    project_data = build_project_data(project)

    try:
        assessment_data = build_assessment_data(assessment)

        if assessment_data["project_id"] != project_id:
            raise ValueError(
                "The saved V2 assessment project ID does not match."
            )

    except ValueError as exc:
        logger.exception(
            "Stored V2 assessment is invalid for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="The saved V2 assessment has an invalid format.",
        ) from exc

    market_data = market_analysis.analysis_json

    try:
        recommendations = generate_recommendations(
            project_data=project_data,
            assessment_data=assessment_data,
            market_data=market_data,
        )

        mitigations = generate_mitigations(
            project_data=project_data,
            assessment_data=assessment_data,
            market_data=market_data,
        )

    except (
        RecommendationServiceError,
        MitigationServiceError,
    ) as error:
        if error.kind == "timeout":
            status_code = 504
        elif error.kind in {
            "configuration",
            "authentication",
            "rate_limit",
            "api_error",
            "generation_error",
        }:
            status_code = 502
        else:
            status_code = 500

        raise HTTPException(
            status_code=status_code,
            detail="Milestone 3 AI analysis could not be generated.",
        ) from error

    saved_result = Milestone3AIResult(
        project_id=project_id,
        assessment_id=assessment.id,
        recommendations_json=recommendations,
        mitigations_json=mitigations,
    )

    try:
        db.add(saved_result)
        db.commit()
        db.refresh(saved_result)
    except Exception as exc:
        db.rollback()
        logger.exception(
            "Failed to save Milestone 3 result for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Milestone 3 result could not be saved.",
        ) from exc

    return {
        "project_id": project_id,
        "status": "success",
        "analysis_id": saved_result.id,
        "assessment_id": assessment.id,
        "created_at": saved_result.created_at,
        "recommendations": recommendations,
        "mitigations": mitigations,
    }


@router.get(
    "/projects/{project_id}/recommendations-mitigations",
)
def get_project_ai_analysis(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    saved_result = (
        db.query(Milestone3AIResult)
        .filter(
            Milestone3AIResult.project_id == project_id
        )
        .order_by(
            Milestone3AIResult.created_at.desc(),
            Milestone3AIResult.id.desc(),
        )
        .first()
    )

    if saved_result is None:
        raise HTTPException(
            status_code=404,
            detail="No Milestone 3 analysis found for this project.",
        )

    try:
        recommendations = RecommendationResult.model_validate(
            saved_result.recommendations_json
        ).model_dump()

        mitigations = MitigationResult.model_validate(
            saved_result.mitigations_json
        ).model_dump()

    except ValidationError as exc:
        logger.exception(
            "Stored Milestone 3 result is invalid for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="The saved Milestone 3 result has an invalid format.",
        ) from exc

    return {
        "project_id": project_id,
        "status": "success",
        "analysis_id": saved_result.id,
        "assessment_id": saved_result.assessment_id,
        "created_at": saved_result.created_at,
        "recommendations": recommendations,
        "mitigations": mitigations,
    }
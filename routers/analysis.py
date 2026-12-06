import logging

from fastapi import APIRouter, Depends, HTTPException
from google.genai.errors import APIError
from sqlalchemy.orm import Session

from database import get_db
from models import MarketAnalysis, Project
from schemas import ProjectCreate
from services.gemini_service import generate_market_analysis_v2

logger = logging.getLogger(__name__)
router = APIRouter()


def mark_analysis_failed(
    db: Session,
    analysis: MarketAnalysis,
    message: str,
) -> None:
    analysis.status = "failed"
    analysis.error_message = message

    try:
        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to record market analysis failure")


@router.post("/projects/{project_id}/market-analysis")
def analyse_market(
    project_id: int,
    db: Session = Depends(get_db),
):
    db_project = db.get(Project, project_id)

    if db_project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    try:
        project = ProjectCreate(
            project_name=db_project.project_name,
            current_stage=db_project.current_stage,
            team_size=db_project.team_size,
            team_roles_covered=db_project.team_roles_covered,
            founder_commitment=db_project.founder_commitment,
            target_launch_months=db_project.target_launch_months,
            project_type=db_project.project_type or "Not known yet",
            description=db_project.description or "Not known yet",
            problem_being_solved=(
                db_project.problem_being_solved or "Not known yet"
            ),
            proposed_solution=(
                db_project.proposed_solution or "Not known yet"
            ),
            industry=db_project.industry or "Not known yet",
            target_customers=(
                db_project.target_customers or "Not known yet"
            ),
            target_audience_description=(
                db_project.target_audience_description or "Not known yet"
            ),
            geographic_scope=(
                db_project.geographic_scope or "Not known yet"
            ),
            location=db_project.location,
            business_model=db_project.business_model or "Not known yet",
            budget=db_project.budget,
            budget_currency=db_project.budget_currency,
            budget_status=db_project.budget_status or "Not known yet",
            runway_months=db_project.runway_months,
            runway_status=db_project.runway_status or "Not known yet",
            known_competitors=db_project.known_competitors or [],
            competitors_status=db_project.competitors_status or "unknown",
        )
    except ValueError as exc:
        logger.exception(
            "Stored project failed validation for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=409,
            detail="Saved project details do not match the current input schema.",
        ) from exc

    db_analysis = MarketAnalysis(
        project_id=project_id,
        status="pending",
    )

    try:
        db.add(db_analysis)
        db.commit()
        db.refresh(db_analysis)
    except Exception as exc:
        db.rollback()
        logger.exception(
            "Failed to create analysis for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Analysis could not be saved",
        ) from exc

    try:
        validated = generate_market_analysis_v2(project, project_id)

        if validated.project_id != project_id:
            raise ValueError("Generated analysis project ID does not match")

        result = validated.model_dump(mode="json")

    except TimeoutError as exc:
        logger.exception(
            "Gemini request timed out for project %d",
            project_id,
        )
        message = "AI analysis timed out. Please try again later."
        mark_analysis_failed(db, db_analysis, message)

        raise HTTPException(
            status_code=504,
            detail=message,
        ) from exc

    except APIError as exc:
        logger.exception(
            "Gemini API failed for project %d",
            project_id,
        )

        status_code = 504 if exc.code == 504 else 502
        message = (
            "AI analysis timed out. Please try again later."
            if status_code == 504
            else "AI analysis is temporarily unavailable. Please try again later."
        )

        mark_analysis_failed(db, db_analysis, message)

        raise HTTPException(
            status_code=status_code,
            detail=message,
        ) from exc

    except Exception as exc:
        logger.exception(
            "MarketAnalysisV2 generation failed for project %d",
            project_id,
        )
        message = "AI analysis could not be generated or validated."
        mark_analysis_failed(db, db_analysis, message)

        raise HTTPException(
            status_code=502,
            detail=message,
        ) from exc

    db_analysis.status = "complete"
    db_analysis.model_used = validated.model
    db_analysis.analysis_json = result
    db_analysis.warnings = (
        validated.quality_metadata.research_limitations or None
    )

    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.exception(
            "Failed to save analysis for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Analysis could not be saved",
        ) from exc

    return {
        "message": {
            "complete": "Market analysis completed",
            "partial": "Market analysis saved with partial research",
            "unavailable": "Market analysis saved, but research is unavailable",
            "ungrounded": "Market analysis saved; AI-generated project summary is unverified",
        }[validated.research_status],
        "project_id": project_id,
        "analysis": result,
    }


@router.get("/projects/{project_id}/market-analysis")
def get_market_analysis(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = db.get(Project, project_id)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    latest = (
        db.query(MarketAnalysis)
        .filter(MarketAnalysis.project_id == project_id)
        .order_by(
            MarketAnalysis.created_at.desc(),
            MarketAnalysis.id.desc(),
        )
        .first()
    )

    if latest is None:
        raise HTTPException(
            status_code=404,
            detail="No analysis found for this project",
        )

    return {
        "project_id": project_id,
        "status": latest.status,
        "model_used": latest.model_used,
        "warnings": latest.warnings,
        "analysis": latest.analysis_json,
    }

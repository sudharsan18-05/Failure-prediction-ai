import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import get_db
from models import (
    MarketAnalysis,
    Milestone3AIResult,
    Project,
    ProjectAssessment,
    ProjectAssessmentV2,
)
from schemas import (
    AssessmentResponse,
    AssessmentResponseV2,
    AssessmentResult,
)
from schemas_recommendations import MitigationResult, RecommendationResult
from services.ai_models import AssessmentV2
from services.assessment_service import (
    MarketAnalysisPrerequisiteError,
    build_assessment_v2,
    create_assessment as build_assessment_v1,
)
from services.assessment_report import build_assessment_report

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Milestone 2"])


def require_project(project_id: int, db: Session) -> Project:
    project = db.get(Project, project_id)

    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    return project


def _optional_ml_risk(project: Project, project_id: int):
    """Return the optional ML estimate without making ML a startup dependency."""
    try:
        from services.ml_service import predict_project_risk

        return predict_project_risk(project)
    except (FileNotFoundError, ModuleNotFoundError, ImportError):
        logger.info(
            "ML model or dependencies unavailable while generating report for project %d",
            project_id,
        )
        return None
    except Exception:
        logger.exception(
            "ML risk estimate failed while generating report for project %d",
            project_id,
        )
        return None


# V1: preserve the existing API and response format.

@router.post(
    "/projects/{project_id}/assessment",
    response_model=AssessmentResponse,
)
def create_assessment(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = require_project(project_id, db)

    try:
        return build_assessment_v1(project, db)
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception(
            "Failed to save V1 assessment for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Assessment could not be saved.",
        ) from exc
    except RuntimeError as exc:
        logger.exception(
            "Failed to generate V1 assessment for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Assessment could not be generated.",
        ) from exc
    except Exception as exc:
        db.rollback()
        logger.exception(
            "V1 assessment failed for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Assessment processing failed.",
        ) from exc


@router.get(
    "/projects/{project_id}/assessment",
    response_model=AssessmentResponse,
)
def get_assessment(
    project_id: int,
    db: Session = Depends(get_db),
):
    require_project(project_id, db)

    assessment = (
        db.query(ProjectAssessment)
        .filter(ProjectAssessment.project_id == project_id)
        .order_by(
            ProjectAssessment.created_at.desc(),
            ProjectAssessment.id.desc(),
        )
        .first()
    )

    if assessment is None:
        raise HTTPException(
            status_code=404,
            detail="No assessment found for this project",
        )

    result = AssessmentResult(
        risk={
            "score": assessment.risk_score,
            "level": assessment.risk_level,
            "factors": assessment.risk_factors,
            "explanation": assessment.risk_explanation,
        },
        swot=assessment.swot_analysis,
        feasibility={
            "score": assessment.feasibility_score,
            "verdict": assessment.feasibility_verdict,
            "explanation": assessment.feasibility_explanation,
            "constraints": assessment.feasibility_constraints,
        },
        missing_information=assessment.missing_information,
        assumptions=assessment.assumptions,
    )

    return AssessmentResponse(
        project_id=project_id,
        assessment_id=assessment.id,
        created_at=assessment.created_at,
        result=result,
    )


# V2: generate and store the complete AssessmentV2 result.

@router.post(
    "/v2/projects/{project_id}/assessment",
    response_model=AssessmentResponseV2,
)
def create_assessment_v2(
    project_id: int,
    db: Session = Depends(get_db),
):
    project = require_project(project_id, db)

    # Use the latest market-analysis attempt.
    market = (
        db.query(MarketAnalysis)
        .filter(MarketAnalysis.project_id == project_id)
        .order_by(
            MarketAnalysis.created_at.desc(),
            MarketAnalysis.id.desc(),
        )
        .first()
    )

    if market is None:
        raise HTTPException(
            status_code=409,
            detail="Generate a V2 market analysis before assessment.",
        )

    if market.status != "complete":
        raise HTTPException(
            status_code=409,
            detail="The latest market analysis is not complete.",
        )

    payload = market.analysis_json

    if (
        not isinstance(payload, dict)
        or payload.get("schema_version") != "2.0"
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "The latest market analysis uses a legacy or unsupported "
                "format. Generate a new V2 market analysis."
            ),
        )

    if payload.get("project_id") != project_id:
        raise HTTPException(
            status_code=409,
            detail="The saved market analysis has a mismatched project ID.",
        )

    try:
        # Reuse the AI service; do not duplicate scoring logic here.
        generated = build_assessment_v2(project, payload)
        result = AssessmentV2.model_validate(generated)

        if result.project_id != project_id:
            raise ValueError(
                "Generated assessment project ID does not match."
            )

        result_json = result.model_dump(mode="json")

    except MarketAnalysisPrerequisiteError as exc:
        logger.warning(
            "Incompatible market analysis for project %d: %s",
            project_id,
            exc,
        )
        raise HTTPException(
            status_code=409,
            detail="A valid V2 market analysis is required.",
        ) from exc

    except TimeoutError as exc:
        logger.exception(
            "V2 assessment timed out for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=504,
            detail="Assessment generation timed out. Please try again.",
        ) from exc

    except APIError as exc:
        logger.exception(
            "AI request failed for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=504 if exc.code == 504 else 502,
            detail="AI assessment is temporarily unavailable.",
        ) from exc

    except (ValidationError, ValueError) as exc:
        logger.exception(
            "Invalid V2 assessment output for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Assessment service returned invalid data.",
        ) from exc

    except Exception as exc:
        logger.exception(
            "V2 assessment generation failed for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=502,
            detail="Assessment could not be generated.",
        ) from exc

    assessment = ProjectAssessmentV2(
        project_id=project_id,
        market_analysis_id=market.id,
        result_json=result_json,
    )

    try:
        db.add(assessment)
        db.flush()
        db.refresh(assessment)

        response = AssessmentResponseV2(
            project_id=project_id,
            assessment_id=assessment.id,
            created_at=assessment.created_at,
            result=result,
        )

        db.commit()

    except Exception as exc:
        db.rollback()
        logger.exception(
            "Failed to save V2 assessment for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Assessment could not be saved.",
        ) from exc

    return response


@router.get(
    "/v2/projects/{project_id}/assessment",
    response_model=AssessmentResponseV2,
)
def get_assessment_v2(
    project_id: int,
    db: Session = Depends(get_db),
):
    require_project(project_id, db)

    assessment = (
        db.query(ProjectAssessmentV2)
        .filter(ProjectAssessmentV2.project_id == project_id)
        .order_by(
            ProjectAssessmentV2.created_at.desc(),
            ProjectAssessmentV2.id.desc(),
        )
        .first()
    )

    if assessment is None:
        raise HTTPException(
            status_code=404,
            detail="No V2 assessment found for this project.",
        )

    try:
        result = AssessmentV2.model_validate(
            assessment.result_json
        )

        if result.project_id != project_id:
            raise ValueError(
                "Stored assessment project ID does not match."
            )

        return AssessmentResponseV2(
            project_id=project_id,
            assessment_id=assessment.id,
            created_at=assessment.created_at,
            result=result,
        )

    except (ValidationError, ValueError) as exc:
        logger.exception(
            "Invalid stored V2 assessment for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="The saved V2 assessment has an invalid format.",
        ) from exc


@router.get(
    "/projects/{project_id}/assessment-report",
    response_class=Response,
    tags=["Milestone 4 Reports"],
)
def download_assessment_report(
    project_id: int,
    db: Session = Depends(get_db),
):
    """Build a downloadable report from saved outputs without calling Gemini."""
    project = require_project(project_id, db)
    assessment = (
        db.query(ProjectAssessmentV2)
        .filter(ProjectAssessmentV2.project_id == project_id)
        .order_by(ProjectAssessmentV2.created_at.desc(), ProjectAssessmentV2.id.desc())
        .first()
    )
    if assessment is None:
        raise HTTPException(
            status_code=404,
            detail="Generate an Assessment V2 before downloading the report.",
        )

    try:
        result = AssessmentV2.model_validate(assessment.result_json)
        if result.project_id != project_id:
            raise ValueError("Assessment project ID does not match")
    except (ValidationError, ValueError) as exc:
        logger.exception("Invalid assessment for report, project %d", project_id)
        raise HTTPException(status_code=500, detail="Saved assessment is invalid.") from exc

    market_record = db.get(MarketAnalysis, assessment.market_analysis_id)
    market_data = (
        market_record.analysis_json
        if market_record is not None and market_record.project_id == project_id
        and isinstance(market_record.analysis_json, dict)
        else None
    )

    saved = (
        db.query(Milestone3AIResult)
        .filter(
            Milestone3AIResult.project_id == project_id,
            Milestone3AIResult.assessment_id == assessment.id,
        )
        .order_by(Milestone3AIResult.created_at.desc(), Milestone3AIResult.id.desc())
        .first()
    )
    milestone3 = None
    if saved is not None:
        try:
            milestone3 = {
                "recommendations": RecommendationResult.model_validate(
                    saved.recommendations_json
                ).model_dump(mode="json"),
                "mitigations": MitigationResult.model_validate(
                    saved.mitigations_json
                ).model_dump(mode="json"),
            }
        except ValidationError:
            logger.exception("Ignoring invalid saved Milestone 3 report data for project %d", project_id)

    # ML is an optional report section; absence of its dependencies/artifact must
    # not prevent the assessment report from being generated.
    ml_risk = _optional_ml_risk(project, project_id)

    report = build_assessment_report(
        project,
        result.model_dump(mode="json"),
        market_data,
        milestone3,
        ml_risk,
    )
    filename = f"ventureanalyzer-assessment-{project_id}.pdf"
    return Response(
        content=report,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )

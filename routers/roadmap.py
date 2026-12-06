import logging

from fastapi import APIRouter, Depends, HTTPException
from google.genai.errors import APIError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from database import get_db
from models import Project, ProjectAssessmentV2
from models_roadmap import ProjectRoadmap
from schemas_roadmap import ProjectRoadmapResponse, RoadmapContent
from services.roadmap_service import RoadmapGenerationError, generate_roadmap


logger = logging.getLogger(__name__)
router = APIRouter(tags=["Project Roadmap"])

PROJECT_FIELDS = (
    "project_name", "project_type", "description", "problem_being_solved",
    "proposed_solution", "industry", "target_customers", "target_audience_description",
    "geographic_scope", "location", "business_model", "budget", "budget_currency",
    "budget_status", "runway_months", "runway_status", "known_competitors",
    "competitors_status", "current_stage", "team_size", "team_roles_covered",
    "founder_commitment", "target_launch_months",
)


def _response(record: ProjectRoadmap) -> ProjectRoadmapResponse:
    try:
        content = RoadmapContent.model_validate(record.roadmap_json)
    except ValidationError as exc:
        logger.exception("Saved roadmap %s does not match the current schema", record.id)
        raise HTTPException(status_code=500, detail="The saved roadmap has an invalid format.") from exc
    return ProjectRoadmapResponse(
        id=record.id,
        project_id=record.project_id,
        assessment_id=record.assessment_id,
        model_used=record.model_used,
        generated_at=record.generated_at,
        roadmap=content,
    )


@router.post("/projects/{project_id}/roadmap", response_model=ProjectRoadmapResponse)
def create_project_roadmap(project_id: int, db: Session = Depends(get_db)):
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found.")

    project_data = {field: getattr(project, field, None) for field in PROJECT_FIELDS}
    assessment = (
        db.query(ProjectAssessmentV2)
        .filter(ProjectAssessmentV2.project_id == project_id)
        .order_by(ProjectAssessmentV2.created_at.desc(), ProjectAssessmentV2.id.desc())
        .first()
    )
    assessment_data = assessment.result_json if assessment is not None else None

    try:
        roadmap_json, model_name = generate_roadmap(project_data, assessment_data)
    except RoadmapGenerationError as exc:
        status = 504 if exc.kind == "timeout" else 502 if exc.kind in {
            "authentication", "rate_limit", "api_error", "generation_error", "configuration"
        } else 500
        raise HTTPException(status_code=status, detail=str(exc)) from exc

    record = ProjectRoadmap(
        project_id=project_id,
        assessment_id=assessment.id if assessment is not None else None,
        model_used=model_name,
        roadmap_json=roadmap_json,
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except Exception as exc:
        db.rollback()
        logger.exception("Could not save roadmap for project %s", project_id)
        raise HTTPException(status_code=500, detail="The generated roadmap could not be saved.") from exc
    return _response(record)


@router.get("/projects/{project_id}/roadmap", response_model=ProjectRoadmapResponse)
def get_project_roadmap(project_id: int, db: Session = Depends(get_db)):
    if db.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found.")
    record = (
        db.query(ProjectRoadmap)
        .filter(ProjectRoadmap.project_id == project_id)
        .order_by(ProjectRoadmap.generated_at.desc(), ProjectRoadmap.id.desc())
        .first()
    )
    if record is None:
        raise HTTPException(status_code=404, detail="No roadmap has been generated for this project.")
    return _response(record)

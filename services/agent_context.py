from copy import deepcopy
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from models import MarketAnalysis, Project, ProjectAssessmentV2
from schemas import ProjectCreate
from services.ai_models import AssessmentV2, MarketAnalysisV2


class AgentContextError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def load_agent_context(
    project_id: int,
    db: Session,
) -> dict[str, Any]:
    """Load validated, matching V2 records without calling AI."""

    project = db.get(Project, project_id)

    if project is None:
        raise AgentContextError(404, "Project not found.")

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
        raise AgentContextError(
            409,
            "Generate an Assessment V2 before asking an agent.",
        )

    # Use the exact market analysis used by this assessment.
    market = db.get(
        MarketAnalysis,
        assessment.market_analysis_id,
    )

    if (
        market is None
        or market.project_id != project_id
        or market.status != "complete"
    ):
        raise AgentContextError(
            409,
            "The assessment's linked market analysis is unavailable.",
        )

    try:
        market_result = MarketAnalysisV2.model_validate(
            market.analysis_json
        )
        assessment_result = AssessmentV2.model_validate(
            assessment.result_json
        )
    except ValidationError as exc:
        raise AgentContextError(
            409,
            "Saved context is incompatible with the V2 contracts.",
        ) from exc

    if (
        market_result.project_id != project_id
        or assessment_result.project_id != project_id
    ):
        raise AgentContextError(
            409,
            "Saved V2 context has a mismatched project ID.",
        )

    # Pass only declared project inputs, not ORM relationships.
    project_context = {
        name: deepcopy(getattr(project, name, None))
        for name in ProjectCreate.model_fields
    }

    return {
        "project_id": project_id,
        "assessment_id": assessment.id,
        "market_analysis_id": market.id,
        "project_context": project_context,
        "market_analysis": market_result.model_dump(mode="json"),
        "assessment": assessment_result.model_dump(mode="json"),
    }
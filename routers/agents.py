import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from database import get_db
from schemas_agents import (
    AgentQuestionRequest,
    AgentQuestionResponse,
)
from services.agent_context import AgentContextError
from services.agent_service import (
    AgentExecutionError,
    answer_project_question,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/milestone3",
    tags=["LangGraph Agents"],
)


@router.post(
    "/projects/{project_id}/agent-question",
    response_model=AgentQuestionResponse,
)
def ask_project_agent(
    project_id: int,
    request: AgentQuestionRequest,
    db: Session = Depends(get_db),
):
    try:
        return answer_project_question(
            project_id=project_id,
            question=request.question,
            db=db,
        )

    except AgentContextError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail=exc.message,
        ) from exc

    except TimeoutError as exc:
        logger.exception(
            "Agent request timed out for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=504,
            detail="The agent request timed out. Please try again.",
        ) from exc

    except AgentExecutionError as exc:
        raise HTTPException(
            status_code=502,
            detail="The agent request could not be completed.",
        ) from exc

    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception(
            "Failed to load agent context for project %d",
            project_id,
        )
        raise HTTPException(
            status_code=500,
            detail="Project context could not be loaded.",
        ) from exc
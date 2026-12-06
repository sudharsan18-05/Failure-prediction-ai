import logging

from sqlalchemy.orm import Session

from schemas_agents import AgentQuestionResponse
from services.agent_context import load_agent_context
from services.milestone3_agents import run_agent_graph
from services.milestone3_agents.shared import (
    FinanceOutput,
    ResearchOutput,
    WhatIfOutput,
)

logger = logging.getLogger(__name__)


class AgentExecutionError(RuntimeError):
    pass


def answer_project_question(
    project_id: int,
    question: str,
    db: Session,
) -> AgentQuestionResponse:
    context = load_agent_context(project_id, db)

    state = {
        "question": question,
        "project_id": project_id,
        "project_context": context["project_context"],
        "market_analysis": context["market_analysis"],
        "assessment": context["assessment"],
    }

    try:
        completed = run_agent_graph(state)

        if not isinstance(completed, dict):
            raise ValueError("Graph returned an invalid state")

        status = completed.get("agent_status")
        selected = completed.get("selected_agent")

        if status == "ambiguous":
            return AgentQuestionResponse(
                project_id=project_id,
                assessment_id=context["assessment_id"],
                market_analysis_id=context["market_analysis_id"],
                selected_agent=None,
                status="ambiguous",
                result=None,
                limitations=[
                    "Please ask a more specific finance, research, "
                    "or what-if question."
                ],
            )

        if status == "error":
            logger.warning(
                "Agent failed for project %d: %s",
                project_id,
                completed.get("errors"),
            )
            return AgentQuestionResponse(
                project_id=project_id,
                assessment_id=context["assessment_id"],
                market_analysis_id=context["market_analysis_id"],
                selected_agent=selected,
                status="error",
                validation_status=completed.get("validation_status"),
                errors=[
                    "The agent could not produce a validated answer."
                ],
            )

        contracts = {
            "finance": FinanceOutput,
            "research": ResearchOutput,
            "what_if": WhatIfOutput,
        }

        if (
            status != "complete"
            or selected not in contracts
            or completed.get("validation_status") != "valid"
        ):
            raise ValueError("Graph did not return a validated result")

        output = contracts[selected].model_validate(
            completed.get("final_response")
        )
        payload = output.model_dump(mode="json")

        return AgentQuestionResponse(
            project_id=project_id,
            assessment_id=context["assessment_id"],
            market_analysis_id=context["market_analysis_id"],
            selected_agent=selected,
            status=("ungrounded" if selected == "research" and payload.get("status") == "ungrounded" else "complete"),
            validation_status="valid",
            result=payload,
            limitations=payload.get("limitations", []),
        )

    except TimeoutError:
        raise
    except Exception as exc:
        logger.exception(
            "Agent execution failed for project %d",
            project_id,
        )
        raise AgentExecutionError(
            "Agent execution could not be completed."
        ) from exc


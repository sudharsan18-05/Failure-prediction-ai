from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from database import get_db
from routers import agents
from schemas_agents import AgentQuestionResponse
from services.agent_context import AgentContextError
from services.agent_service import AgentExecutionError


@pytest.fixture
def api():
    app = FastAPI()
    app.include_router(agents.router)

    db = MagicMock()

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db

    with TestClient(app) as client:
        yield client, db

    app.dependency_overrides.clear()


def test_question_returns_agent_result(api, monkeypatch):
    client, db = api
    captured = {}

    def fake_answer(**kwargs):
        captured.update(kwargs)
        return AgentQuestionResponse(
            project_id=8,
            assessment_id=19,
            market_analysis_id=12,
            selected_agent="finance",
            status="complete",
            validation_status="valid",
            result={
                "answer": "Synthetic test answer.",
                "calculation_results": {},
                "calculation_table": [],
                "missing_inputs": ["runway_months"],
                "limitations": ["Test only"],
            },
            limitations=["Test only"],
        )

    monkeypatch.setattr(
        agents,
        "answer_project_question",
        fake_answer,
    )

    response = client.post(
        "/milestone3/projects/8/agent-question",
        json={"question": "  Does my runway cover launch?  "},
    )

    assert response.status_code == 200
    assert response.json()["assessment_id"] == 19
    assert response.json()["market_analysis_id"] == 12
    assert response.json()["result"]["answer"] == (
        "Synthetic test answer."
    )
    assert captured == {
        "project_id": 8,
        "question": "Does my runway cover launch?",
        "db": db,
    }


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 4001},
        {"question": "Runway?", "unexpected": True},
    ],
)
def test_invalid_question_is_rejected_before_service(
    api,
    monkeypatch,
    body,
):
    client, _ = api
    service = MagicMock()
    monkeypatch.setattr(
        agents,
        "answer_project_question",
        service,
    )

    response = client.post(
        "/milestone3/projects/8/agent-question",
        json=body,
    )

    assert response.status_code == 422
    service.assert_not_called()


@pytest.mark.parametrize(
    "error, expected_status",
    [
        (AgentContextError(404, "Project not found."), 404),
        (
            AgentContextError(
                409,
                "Generate an Assessment V2 before asking an agent.",
            ),
            409,
        ),
        (TimeoutError("Synthetic timeout"), 504),
        (AgentExecutionError("Synthetic failure"), 502),
        (SQLAlchemyError("Synthetic database failure"), 500),
    ],
)
def test_service_failures_return_controlled_responses(
    api,
    monkeypatch,
    error,
    expected_status,
):
    client, db = api

    def fail(**kwargs):
        raise error

    monkeypatch.setattr(
        agents,
        "answer_project_question",
        fail,
    )

    response = client.post(
        "/milestone3/projects/8/agent-question",
        json={"question": "Does my runway cover launch?"},
    )

    assert response.status_code == expected_status
    assert "detail" in response.json()

    if isinstance(error, SQLAlchemyError):
        db.rollback.assert_called_once()


@pytest.mark.parametrize("status", ["ambiguous", "error", "ungrounded"])
def test_graph_status_is_preserved(api, monkeypatch, status):
    client, _ = api

    def fake_answer(**kwargs):
        return AgentQuestionResponse(
            project_id=8,
            assessment_id=19,
            market_analysis_id=12,
            status=status,
            result={"status": "ungrounded", "limitations": ["Not externally verified."]} if status == "ungrounded" else None,
            errors=["Test error"] if status == "error" else [],
            limitations=["Not externally verified." if status == "ungrounded" else "Please clarify your question"],
        )

    monkeypatch.setattr(
        agents,
        "answer_project_question",
        fake_answer,
    )

    response = client.post(
        "/milestone3/projects/8/agent-question",
        json={"question": "Help me"},
    )

    assert response.status_code == 200
    assert response.json()["status"] == status
    if status == "ungrounded":
        assert response.json()["result"]["status"] == "ungrounded"
        assert response.json()["limitations"] == ["Not externally verified."]
    else:
        assert response.json()["result"] is None

import importlib
from copy import deepcopy

import pytest

from services import agent_service


@pytest.fixture
def context(monkeypatch):
    data = {
        "project_id": 8,
        "assessment_id": 19,
        "market_analysis_id": 12,
        "project_context": {
            "project_name": "Synthetic test project",
            "runway_months": 6,
            "target_launch_months": 3,
        },
        "market_analysis": {
            "schema_version": "2.0",
            "market_analysis": {
                "opportunities": [
                    {
                        "title": "Learning market trend",
                        "description": (
                            "College learning market trends show "
                            "demand for practical exercises."
                        ),
                        "evidence_status": "source_verified",
                        "source_ids": ["TEST1"],
                    }
                ],
            },
            "competitor_analysis": {},
            "domain_signals": {},
            "quality_metadata": {
                "sources": [
                    {
                        "source_id": "TEST1",
                        "title": "Synthetic source",
                        "url": "https://example.test/research",
                        "supporting_excerpt": (
                            "College learning market trends show "
                            "demand for practical exercises."
                        ),
                    }
                ]
            },
        },
        "assessment": {
            "schema_version": "2.0",
            "project_id": 8,
        },
    }

    monkeypatch.setattr(
        agent_service,
        "load_agent_context",
        lambda project_id, db: deepcopy(data),
    )

    return data


def test_real_finance_graph_through_backend_service(context):
    original = deepcopy(context)

    response = agent_service.answer_project_question(
        project_id=8,
        question="Does my runway cover launch?",
        db=None,
    )

    assert response.status == "complete"
    assert response.selected_agent == "finance"
    assert response.validation_status == "valid"
    assert response.assessment_id == 19
    assert response.market_analysis_id == 12

    calculations = response.result["calculation_results"]
    assert calculations["runway_shortfall_months"] == 0
    assert calculations["runway_surplus_months"] == 3
    assert context == original


def test_real_graph_handles_ambiguous_question(context):
    response = agent_service.answer_project_question(
        project_id=8,
        question="Hello",
        db=None,
    )

    assert response.status == "ambiguous"
    assert response.selected_agent is None
    assert response.result is None
    assert response.limitations


def test_real_research_graph_reuses_existing_evidence(
    context,
    monkeypatch,
):
    research_module = importlib.import_module(
        "services.milestone3_agents.research_agent"
    )

    def must_not_call_external_search(*args, **kwargs):
        pytest.fail(
            "Existing evidence should answer this synthetic question"
        )

    monkeypatch.setattr(
        research_module,
        "research_question",
        must_not_call_external_search,
    )

    response = agent_service.answer_project_question(
        project_id=8,
        question="What are the college learning market trends?",
        db=None,
    )

    assert response.status == "complete"
    assert response.selected_agent == "research"
    assert response.validation_status == "valid"
    assert response.result["claims"]
    assert response.result["sources_used"][0]["source_id"] == "TEST1"


@pytest.mark.parametrize(
    "missing_fields",
    [
        ("target_launch_months",),
        ("runway_months",),
        ("runway_months", "target_launch_months"),
    ],
)
def test_finance_reports_only_missing_runway_inputs(
    context,
    missing_fields,
):
    for field in missing_fields:
        context["project_context"][field] = None

    original = deepcopy(context)

    response = agent_service.answer_project_question(
        project_id=8,
        question="Does my runway cover launch?",
        db=None,
    )

    assert response.status == "complete"
    assert response.selected_agent == "finance"
    assert response.validation_status == "valid"
    assert response.errors == []

    assert response.result["calculation_results"] == {}
    assert response.result["calculation_table"] == []
    assert set(response.result["missing_inputs"]) == set(missing_fields)
    assert response.result["limitations"]
    assert context == original

from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from models import MarketAnalysis, Project, ProjectAssessmentV2
from schemas import ProjectCreate
from services.agent_context import AgentContextError, load_agent_context


@pytest.fixture
def context_records():
    # Reuse the existing V2 fixture without modifying its test file.
    fixture_file = Path(__file__).with_name("test_milestone3_v2.py")
    fixture = run_path(str(fixture_file))
    assessment_payload = fixture["v2_assessment_payload"]()

    project = Project(
        id=8,
        **ProjectCreate(
            project_name="Agent context test",
            team_size=3,
            team_roles_covered=["Engineering"],
        ).model_dump(),
    )

    market_payload = {
        "schema_version": "2.0",
        "project_id": 8,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": "test-model",
        "research_status": "unavailable",
        "market_analysis": {},
        "competitor_analysis": {},
        "domain_signals": {},
        "quality_metadata": {
            "missing_information": ["Research evidence"],
            "research_limitations": ["Synthetic test data"],
        },
    }

    market = SimpleNamespace(
        id=12,
        project_id=8,
        status="complete",
        analysis_json=market_payload,
    )
    assessment = SimpleNamespace(
        id=19,
        project_id=8,
        market_analysis_id=12,
        result_json=assessment_payload,
    )

    db = MagicMock()

    def get_record(model, record_id):
        if model is Project and record_id == 8:
            return project
        if model is MarketAnalysis and record_id == 12:
            return market
        return None

    db.get.side_effect = get_record
    db.query.return_value.filter.return_value.order_by.return_value.first.return_value = (
        assessment
    )

    return db, project, market, assessment


def test_loads_matching_v2_context(context_records):
    db, project, market, assessment = context_records

    result = load_agent_context(8, db)

    assert result["project_id"] == project.id
    assert result["assessment_id"] == assessment.id
    assert result["market_analysis_id"] == market.id
    assert result["market_analysis"]["schema_version"] == "2.0"
    assert result["assessment"]["schema_version"] == "2.0"
    assert result["project_context"]["team_size"] == 3

    db.query.assert_called_once_with(ProjectAssessmentV2)
    db.get.assert_any_call(
        MarketAnalysis,
        assessment.market_analysis_id,
    )
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_returned_context_does_not_mutate_saved_data(context_records):
    db, project, market, assessment = context_records
    original_market = deepcopy(market.analysis_json)
    original_assessment = deepcopy(assessment.result_json)

    result = load_agent_context(8, db)
    result["project_context"]["team_roles_covered"].append("Domain")
    result["market_analysis"]["quality_metadata"]["sources"].append({})
    result["assessment"]["assumptions"].append("Changed in test")

    assert project.team_roles_covered == ["Engineering"]
    assert market.analysis_json == original_market
    assert assessment.result_json == original_assessment


def test_missing_project_returns_404(context_records):
    db, *_ = context_records

    with pytest.raises(AgentContextError) as error:
        load_agent_context(999999, db)

    assert error.value.status_code == 404
    db.query.assert_not_called()


def test_missing_assessment_returns_409(context_records):
    db, *_ = context_records
    db.query.return_value.filter.return_value.order_by.return_value.first.return_value = (
        None
    )

    with pytest.raises(AgentContextError) as error:
        load_agent_context(8, db)

    assert error.value.status_code == 409


@pytest.mark.parametrize(
    "case",
    ["missing", "wrong_project", "failed"],
)
def test_invalid_linked_market_returns_409(context_records, case):
    db, _, market, _ = context_records

    if case == "missing":
        db.get.side_effect = lambda model, record_id: (
            context_records[1] if model is Project else None
        )
    elif case == "wrong_project":
        market.project_id = 99
    else:
        market.status = "failed"

    with pytest.raises(AgentContextError) as error:
        load_agent_context(8, db)

    assert error.value.status_code == 409


@pytest.mark.parametrize("record", ["market", "assessment"])
def test_rejects_legacy_payload(context_records, record):
    db, _, market, assessment = context_records

    if record == "market":
        market.analysis_json = {"schema_version": "1.0"}
    else:
        assessment.result_json = {"risk": {}, "swot": {}}

    with pytest.raises(AgentContextError) as error:
        load_agent_context(8, db)

    assert error.value.status_code == 409


@pytest.mark.parametrize("record", ["market", "assessment"])
def test_rejects_payload_project_mismatch(context_records, record):
    db, _, market, assessment = context_records

    if record == "market":
        market.analysis_json["project_id"] = 99
    else:
        assessment.result_json["project_id"] = 99

    with pytest.raises(AgentContextError) as error:
        load_agent_context(8, db)

    assert error.value.status_code == 409
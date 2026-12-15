from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import get_db
from models import (
    Base,
    MarketAnalysis,
    Project,
    ProjectAssessmentV2,
)
from routers import assessments
from services.ai_models import AssessmentV2


# SQLite test support only. PostgreSQL still uses JSONB.
@compiles(JSONB, "sqlite")
def compile_jsonb_for_sqlite(type_, compiler, **kwargs):
    return "JSON"


@pytest.fixture
def setup():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    project = Project(project_name="Backend V2 test")
    session.add(project)
    session.commit()

    project_id = project.id
    app = FastAPI()
    app.include_router(assessments.router)

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db

    try:
        with TestClient(app) as client:
            yield client, session, project_id
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def save_market(session, project_id, payload, status="complete"):
    market = MarketAnalysis(
        project_id=project_id,
        status=status,
        analysis_json=payload,
    )
    session.add(market)
    session.commit()
    return market


def make_result(project_id):
    category = {
        "score": None,
        "status": "insufficient_information",
        "risk_level": "unknown",
        "explanation": "Synthetic API test fixture",
    }
    metric = {
        "score": None,
        "status": "insufficient_information",
        "explanation": "Synthetic API test fixture",
    }

    return AssessmentV2.model_validate({
        "schema_version": "2.0",
        "project_id": project_id,
        "generated_at": datetime.now(timezone.utc),
        "risk_assessment": {
            "overall_risk_score": None,
            "risk_level": "unknown",
            "categories": {
                name: dict(category)
                for name in (
                    "financial",
                    "market",
                    "technical",
                    "operational",
                    "execution",
                )
            },
            "scoring_coverage_pct": 0,
        },
        "feasibility": {
            "feasibility_score": None,
            "feasibility_level": "unknown",
            "assessment_metrics": {
                name: dict(metric)
                for name in (
                    "financial_sustainability",
                    "team_capability",
                    "competitive_advantage",
                    "resource_availability",
                )
            },
            "scoring_coverage_pct": 0,
        },
        "success_prediction": {
            "success_probability": None,
            "label": "unknown",
            "explanation": "Synthetic API test fixture",
            "coverage_status": "insufficient_information",
        },
        "swot_analysis": {
            name: [{
                "description": "Synthetic API test fixture",
                "evidence_status": "user_provided",
            }]
            for name in (
                "strengths",
                "weaknesses",
                "opportunities",
                "threats",
            )
        },
        "missing_information": ["Test evidence"],
        "assumptions": ["Test fixture only"],
        "assessment_metadata": {
            "market_analysis_schema_version": "2.0",
            "evidence_coverage": "low",
        },
    })


def prepare_generation(setup, monkeypatch):
    client, session, project_id = setup
    payload = {
        "schema_version": "2.0",
        "project_id": project_id,
    }
    market = save_market(session, project_id, payload)
    result = make_result(project_id)
    calls = []

    def fake_builder(project, supplied_market):
        calls.append((project.id, supplied_market))
        return result

    monkeypatch.setattr(
        assessments,
        "build_assessment_v2",
        fake_builder,
    )
    return client, session, project_id, market, result, calls


def test_v2_post_saves_complete_result_and_get_retrieves_it(
    setup, monkeypatch
):
    client, session, pid, market, result, calls = (
        prepare_generation(setup, monkeypatch)
    )

    created = client.post(f"/v2/projects/{pid}/assessment")
    assert created.status_code == 200, created.text

    body = created.json()
    assert body["result"] == result.model_dump(mode="json")
    assert calls == [(pid, market.analysis_json)]

    saved = session.get(
        ProjectAssessmentV2,
        body["assessment_id"],
    )
    assert saved.project_id == pid
    assert saved.market_analysis_id == market.id
    assert saved.result_json == body["result"]

    loaded = client.get(f"/v2/projects/{pid}/assessment")
    assert loaded.status_code == 200, loaded.text
    assert loaded.json() == body


@pytest.mark.parametrize("method", ["get", "post"])
def test_v2_missing_project_returns_404(setup, method):
    client, _, _ = setup
    response = getattr(client, method)(
        "/v2/projects/999999/assessment"
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Project not found"


def test_v2_missing_assessment_returns_404(setup):
    client, _, pid = setup
    response = client.get(f"/v2/projects/{pid}/assessment")
    assert response.status_code == 404
    assert response.json()["detail"] == (
        "No V2 assessment found for this project."
    )


@pytest.mark.parametrize(
    "case",
    ["missing", "failed", "legacy", "wrong_project"],
)
def test_v2_invalid_market_prerequisites_do_not_call_ai(
    setup, monkeypatch, case
):
    client, session, pid = setup

    if case == "failed":
        save_market(session, pid, None, status="failed")
    elif case == "legacy":
        save_market(session, pid, {"market_analysis": {}})
    elif case == "wrong_project":
        save_market(session, pid, {
            "schema_version": "2.0",
            "project_id": pid + 1,
        })

    def must_not_run(*args):
        pytest.fail("AI must not run for invalid prerequisites")

    monkeypatch.setattr(
        assessments, "build_assessment_v2", must_not_run
    )

    response = client.post(f"/v2/projects/{pid}/assessment")
    assert response.status_code == 409
    assert session.query(ProjectAssessmentV2).count() == 0


def test_v2_failed_latest_market_does_not_use_older_success(
    setup, monkeypatch
):
    client, session, pid = setup
    save_market(session, pid, {
        "schema_version": "2.0",
        "project_id": pid,
    })
    save_market(session, pid, None, status="failed")

    def must_not_run(*args):
        pytest.fail("An older analysis must not be silently reused")

    monkeypatch.setattr(
        assessments, "build_assessment_v2", must_not_run
    )
    response = client.post(f"/v2/projects/{pid}/assessment")
    assert response.status_code == 409


@pytest.mark.parametrize(
    "error, expected_status",
    [
        (TimeoutError("Test timeout"), 504),
        (RuntimeError("Test AI failure"), 502),
    ],
)
def test_v2_generation_failure_saves_nothing(
    setup, monkeypatch, error, expected_status
):
    client, session, pid, _, _, _ = prepare_generation(
        setup, monkeypatch
    )

    def fail(*args):
        raise error

    monkeypatch.setattr(assessments, "build_assessment_v2", fail)

    response = client.post(f"/v2/projects/{pid}/assessment")
    assert response.status_code == expected_status
    assert session.query(ProjectAssessmentV2).count() == 0


def test_v2_invalid_output_is_not_saved(setup, monkeypatch):
    client, session, pid, _, _, _ = prepare_generation(
        setup, monkeypatch
    )
    monkeypatch.setattr(
        assessments,
        "build_assessment_v2",
        lambda *_: {"schema_version": "2.0"},
    )

    response = client.post(f"/v2/projects/{pid}/assessment")
    assert response.status_code == 502
    assert session.query(ProjectAssessmentV2).count() == 0


def test_v2_commit_failure_rolls_back(setup, monkeypatch):
    client, session, pid, _, _, _ = prepare_generation(
        setup, monkeypatch
    )

    def fail_commit():
        raise SQLAlchemyError("Synthetic commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(session, "commit", fail_commit)
        response = client.post(f"/v2/projects/{pid}/assessment")

    assert response.status_code == 500
    assert session.query(ProjectAssessmentV2).count() == 0
    assert session.get(Project, pid) is not None


def test_v2_get_returns_latest_snapshot(setup, monkeypatch):
    client, _, pid, _, _, _ = prepare_generation(
        setup, monkeypatch
    )
    first = client.post(f"/v2/projects/{pid}/assessment")
    second = client.post(f"/v2/projects/{pid}/assessment")

    assert first.status_code == second.status_code == 200
    assert first.json()["assessment_id"] != (
        second.json()["assessment_id"]
    )

    loaded = client.get(f"/v2/projects/{pid}/assessment")
    assert loaded.json() == second.json()


def test_v2_get_rejects_corrupt_saved_payload(setup):
    client, session, pid = setup
    market = save_market(session, pid, {
        "schema_version": "2.0",
        "project_id": pid,
    })
    session.add(ProjectAssessmentV2(
        project_id=pid,
        market_analysis_id=market.id,
        result_json={"schema_version": "unsupported"},
    ))
    session.commit()

    response = client.get(f"/v2/projects/{pid}/assessment")
    assert response.status_code == 500


def test_assessment_report_download_contains_saved_v2_result(
    setup, monkeypatch
):
    client, session, pid, _, _, _ = prepare_generation(setup, monkeypatch)
    project = session.get(Project, pid)
    project.project_name = "<script>unsafe</script> Venture"
    project.description = "A project description for the report."
    session.commit()

    created = client.post(f"/v2/projects/{pid}/assessment")
    assert created.status_code == 200
    monkeypatch.setattr(assessments, "_optional_ml_risk", lambda *_: None)

    response = client.get(f"/projects/{pid}/assessment-report")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
    assert f"attachment; filename=\"ventureanalyzer-assessment-{pid}.pdf\"" in response.headers["content-disposition"]
    assert response.content.startswith(b"%PDF-")
    assert response.content.rstrip().endswith(b"%%EOF")


def test_assessment_report_requires_a_saved_v2_assessment(setup):
    client, _, pid = setup

    response = client.get(f"/projects/{pid}/assessment-report")

    assert response.status_code == 404
    assert "Generate an Assessment V2" in response.json()["detail"]

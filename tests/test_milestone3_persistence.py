from datetime import datetime, timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import get_db
from models import (
    Base,
    MarketAnalysis,
    Milestone3AIResult,
    Project,
    ProjectAssessmentV2,
)
from routers import milestone3
from tests.test_milestone3_v2 import v2_assessment_payload


@compiles(JSONB, "sqlite")
def compile_jsonb_for_sqlite(type_, compiler, **kwargs):
    return "JSON"


@pytest.fixture
def milestone3_client(monkeypatch):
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

    project = Project(
        project_name="Milestone 3 persistence test"
    )
    session.add(project)
    session.commit()

    market = MarketAnalysis(
        project_id=project.id,
        status="complete",
        analysis_json={
            "schema_version": "2.0",
            "project_id": project.id,
        },
    )
    session.add(market)
    session.flush()

    assessment_payload = v2_assessment_payload()
    assessment_payload["project_id"] = project.id

    assessment = ProjectAssessmentV2(
        project_id=project.id,
        market_analysis_id=market.id,
        result_json=assessment_payload,
    )
    session.add(assessment)
    session.commit()

    recommendations = {
        "summary": "Saved recommendation result.",
        "recommendations": [
            {
                "title": "Improve the project",
                "category": "Project Improvement",
                "priority": "High",
                "problem": "Evidence is incomplete.",
                "action": "Collect the missing evidence.",
                "expected_outcome": "Better planning.",
            }
        ],
        "execution_roadmap": ["Collect evidence"],
        "assumptions": [],
        "missing_information": ["Evidence"],
    }
    mitigations = {"mitigations": []}

    monkeypatch.setattr(
        milestone3,
        "generate_recommendations",
        lambda **kwargs: recommendations,
    )
    monkeypatch.setattr(
        milestone3,
        "generate_mitigations",
        lambda **kwargs: mitigations,
    )

    app = FastAPI()
    app.include_router(milestone3.router)

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db

    try:
        with TestClient(app) as client:
            yield (
                client,
                session,
                project.id,
                recommendations,
                mitigations,
            )
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def test_post_saves_and_get_returns_latest_milestone3_result(
    milestone3_client,
):
    client, session, project_id, recommendations, mitigations = (
        milestone3_client
    )

    created = client.post(
        f"/milestone3/projects/{project_id}/recommendations-mitigations"
    )
    assert created.status_code == 200, created.text

    body = created.json()
    assert body["recommendations"] == recommendations
    assert body["mitigations"] == mitigations
    assert session.query(Milestone3AIResult).count() == 1

    loaded = client.get(
        f"/milestone3/projects/{project_id}/recommendations-mitigations"
    )
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["analysis_id"] == body["analysis_id"]
    assert loaded.json()["assessment_id"] == body["assessment_id"]
    assert loaded.json()["recommendations"] == recommendations
    assert loaded.json()["mitigations"] == mitigations


def test_get_returns_404_when_no_milestone3_result(
    milestone3_client,
):
    client, _, project_id, _, _ = milestone3_client

    response = client.get(
        f"/milestone3/projects/{project_id}/recommendations-mitigations"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "No Milestone 3 analysis found for this project."
    )


def test_generation_uses_assessment_linked_market_analysis(
    milestone3_client,
    monkeypatch,
):
    client, session, project_id, recommendations, mitigations = (
        milestone3_client
    )

    assessment = (
        session.query(ProjectAssessmentV2)
        .filter(
            ProjectAssessmentV2.project_id == project_id
        )
        .one()
    )
    linked_market = session.get(
        MarketAnalysis,
        assessment.market_analysis_id,
    )

    # Explicit dates ensure this unrelated analysis is newer.
    linked_market.created_at = datetime(2026, 1, 1)

    newer_market = MarketAnalysis(
        project_id=project_id,
        status="complete",
        created_at=linked_market.created_at + timedelta(days=1),
        analysis_json={
            "schema_version": "2.0",
            "project_id": project_id,
            "test_marker": "newer_unlinked_analysis",
        },
    )
    session.add(newer_market)
    session.commit()

    captured = {}

    def fake_recommendations(**kwargs):
        captured["recommendations_market"] = kwargs["market_data"]
        return recommendations

    def fake_mitigations(**kwargs):
        captured["mitigations_market"] = kwargs["market_data"]
        return mitigations

    monkeypatch.setattr(
        milestone3,
        "generate_recommendations",
        fake_recommendations,
    )
    monkeypatch.setattr(
        milestone3,
        "generate_mitigations",
        fake_mitigations,
    )

    response = client.post(
        f"/milestone3/projects/{project_id}/recommendations-mitigations"
    )

    assert response.status_code == 200, response.text
    assert response.json()["assessment_id"] == assessment.id
    assert (
        captured["recommendations_market"]
        == linked_market.analysis_json
    )
    assert (
        captured["mitigations_market"]
        == linked_market.analysis_json
    )
    assert (
        captured["recommendations_market"]
        != newer_market.analysis_json
    )

    saved = session.query(Milestone3AIResult).one()
    assert saved.assessment_id == assessment.id


def test_invalid_linked_market_does_not_fall_back_to_newer_analysis(
    milestone3_client,
    monkeypatch,
):
    client, session, project_id, _, _ = milestone3_client

    assessment = (
        session.query(ProjectAssessmentV2)
        .filter(
            ProjectAssessmentV2.project_id == project_id
        )
        .one()
    )
    linked_market = session.get(
        MarketAnalysis,
        assessment.market_analysis_id,
    )
    linked_market.status = "failed"
    linked_market.created_at = datetime(2026, 1, 1)

    session.add(
        MarketAnalysis(
            project_id=project_id,
            status="complete",
            created_at=linked_market.created_at + timedelta(days=1),
            analysis_json={
                "schema_version": "2.0",
                "project_id": project_id,
            },
        )
    )
    session.commit()

    def must_not_generate(**kwargs):
        pytest.fail(
            "AI must not run with invalid linked market context"
        )

    monkeypatch.setattr(
        milestone3,
        "generate_recommendations",
        must_not_generate,
    )
    monkeypatch.setattr(
        milestone3,
        "generate_mitigations",
        must_not_generate,
    )

    response = client.post(
        f"/milestone3/projects/{project_id}/recommendations-mitigations"
    )

    assert response.status_code == 409, response.text
    assert session.query(Milestone3AIResult).count() == 0
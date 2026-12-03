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

    project = Project(project_name="Milestone 3 persistence test")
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
            yield client, session, project.id, recommendations, mitigations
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


def test_get_returns_404_when_no_milestone3_result(milestone3_client):
    client, _, project_id, _, _ = milestone3_client

    response = client.get(
        f"/milestone3/projects/{project_id}/recommendations-mitigations"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "No Milestone 3 analysis found for this project."
    )

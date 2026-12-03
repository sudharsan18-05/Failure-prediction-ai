import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker

from database import get_db
from models import Base, MarketAnalysis, Project, ProjectAssessment
from routers.assessments import router
from schemas import SWOTAnalysis
from services import assessment_service, feasibility, swot


@pytest.fixture
def db_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def make_project(session):
    project = Project(
        project_name="Example",
        project_type="Startup",
        description="Not known yet",
        problem_being_solved="Not known yet",
        proposed_solution="Not known yet",
        industry="Not known yet",
        target_customers="Not known yet",
        target_audience_description="Not known yet",
        geographic_scope="Not known yet",
        business_model="Not known yet",
        budget_status="Not known yet",
        runway_status="Not known yet",
        known_competitors=[],
        competitors_status="unknown",
    )
    session.add(project)
    session.commit()
    return project


def test_risk_and_feasibility_return_insufficient_without_scores():
    project = Project(project_name="Example")
    risk = feasibility.assess_risk(project, None)
    feasible = feasibility.assess_feasibility(project, None)
    assert risk.score is None
    assert risk.level == "unknown"
    assert risk.factors
    assert feasible.score is None
    assert feasible.verdict == "insufficient_information"


def test_swot_validates_generated_json(monkeypatch):
    payload = {key: [f"{key} {index}" for index in range(3)] for key in ("strengths", "weaknesses", "opportunities", "threats")}

    class Models:
        def generate_content(self, **kwargs):
            return type("Response", (), {"text": json.dumps(payload)})()

    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())
    assert swot.generate_swot(Project(project_name="Example"), None) == SWOTAnalysis(**payload)


def test_swot_prompt_uses_project_and_market_provenance(monkeypatch):
    captured = {}
    payload = {key: [f"{key} {index}" for index in range(3)] for key in ("strengths", "weaknesses", "opportunities", "threats")}

    class Models:
        def generate_content(self, **kwargs):
            captured.update(kwargs)
            return type("Response", (), {"text": json.dumps(payload)})()

    project = Project(project_name="Solar Ledger", industry="Energy")
    market = {
        "market_analysis": {"growth_trends": [{"trend": "Trend text", "confidence": "low", "source_url": "https://example.test/trend"}]},
        "competitor_analysis": {"status": "insufficient", "competitors": [{"name": "Unverified"}]},
        "missing_information": ["customer_validation"],
        "assumptions": ["Market estimate is uncertain"],
    }
    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())

    swot.generate_swot(project, market)
    prompt = captured["contents"]
    assert "Solar Ledger" in prompt
    assert "confidence" in prompt and "https://example.test/trend" in prompt
    assert "customer_validation" in prompt
    assert "Market estimate is uncertain" in prompt
    assert "competitor_analysis.status is insufficient" in prompt
    assert "Unverified" not in prompt


def test_swot_prompt_handles_missing_market_analysis(monkeypatch):
    captured = {}
    payload = {key: [f"{key} {index}" for index in range(3)] for key in ("strengths", "weaknesses", "opportunities", "threats")}

    class Models:
        def generate_content(self, **kwargs):
            captured.update(kwargs)
            return type("Response", (), {"text": json.dumps(payload)})()

    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())
    swot.generate_swot(Project(project_name="Example"), None)
    assert "No stored MarketAnalysis is available" in captured["contents"]


def test_swot_rejects_invalid_json(monkeypatch):
    class Models:
        def generate_content(self, **kwargs):
            return type("Response", (), {"text": '{"strengths": []}'})()

    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())
    with pytest.raises(RuntimeError, match="SWOT generation failed"):
        swot.generate_swot(Project(project_name="Example"), None)


@pytest.mark.parametrize("quadrant", ["strengths", "weaknesses", "opportunities", "threats"])
def test_swot_rejects_empty_quadrant(monkeypatch, quadrant):
    payload = {key: [f"{key} {index}" for index in range(3)] for key in ("strengths", "weaknesses", "opportunities", "threats")}
    payload[quadrant] = []

    class Models:
        def generate_content(self, **kwargs):
            return type("Response", (), {"text": json.dumps(payload)})()

    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())
    with pytest.raises(RuntimeError, match=f"SWOT generation failed: {quadrant}"):
        swot.generate_swot(Project(project_name="Example"), None)


def test_swot_rejects_quadrant_with_more_than_five_points(monkeypatch):
    payload = {key: [f"{key} {index}" for index in range(3)] for key in ("strengths", "weaknesses", "opportunities", "threats")}
    payload["threats"] = [f"Threat {index}" for index in range(6)]

    class Models:
        def generate_content(self, **kwargs):
            return type("Response", (), {"text": json.dumps(payload)})()

    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())
    with pytest.raises(RuntimeError, match="SWOT generation failed: threats"):
        swot.generate_swot(Project(project_name="Example"), None)


def test_swot_propagates_gemini_failure(monkeypatch):
    class Models:
        def generate_content(self, **kwargs):
            raise RuntimeError("offline")

    monkeypatch.setattr(swot, "get_client", lambda: type("Client", (), {"models": Models()})())
    with pytest.raises(RuntimeError, match="SWOT generation failed"):
        swot.generate_swot(Project(project_name="Example"), None)


def test_assessment_persists_and_returns_contract(db_session, monkeypatch):
    project = make_project(db_session)
    market = MarketAnalysis(project_id=project.id, status="complete", analysis_json={"market_analysis": {}})
    db_session.add(market)
    db_session.commit()
    monkeypatch.setattr(assessment_service, "generate_swot", lambda project, market: SWOTAnalysis(
        strengths=[], weaknesses=[], opportunities=[], threats=[]
    ))

    result = assessment_service.create_assessment(project, db_session)
    saved = db_session.query(ProjectAssessment).filter_by(project_id=project.id).one()
    assert result.assessment_id == saved.id
    assert result.result.risk.score is None
    assert result.result.feasibility.verdict == "insufficient_information"
    assert saved.swot_analysis == {"strengths": [], "weaknesses": [], "opportunities": [], "threats": []}


def test_assessment_commit_failure_rolls_back_and_propagates(db_session, monkeypatch):
    project = make_project(db_session)
    monkeypatch.setattr(assessment_service, "generate_swot", lambda project, market: SWOTAnalysis(
        strengths=[], weaknesses=[], opportunities=[], threats=[]
    ))
    original_commit = db_session.commit
    original_rollback = db_session.rollback
    rollback_calls = []

    def fail_commit():
        raise RuntimeError("commit failed")

    def track_rollback():
        rollback_calls.append(True)
        return original_rollback()

    monkeypatch.setattr(db_session, "commit", fail_commit)
    monkeypatch.setattr(db_session, "rollback", track_rollback)

    with pytest.raises(RuntimeError, match="commit failed"):
        assessment_service.create_assessment(project, db_session)

    assert rollback_calls == [True]
    monkeypatch.setattr(db_session, "commit", original_commit)
    assert db_session.query(Project).count() == 1
    assert db_session.query(ProjectAssessment).count() == 0


def test_post_and_get_latest_assessment(db_session, monkeypatch):
    project = make_project(db_session)
    monkeypatch.setattr(assessment_service, "generate_swot", lambda project, market: SWOTAnalysis(
        strengths=["S"], weaknesses=[], opportunities=[], threats=[]
    ))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db_session

    with TestClient(app) as client:
        created = client.post(f"/projects/{project.id}/assessment")
        assert created.status_code == 200, created.text
        assert created.json()["result"]["swot"]["strengths"] == ["S"]
        loaded = client.get(f"/projects/{project.id}/assessment")
        assert loaded.status_code == 200
        assert loaded.json()["assessment_id"] == created.json()["assessment_id"]


def test_post_returns_502_when_swot_generation_fails(db_session, monkeypatch):
    project = make_project(db_session)
    monkeypatch.setattr(assessment_service, "generate_swot", lambda *_: (_ for _ in ()).throw(RuntimeError("SWOT generation failed")))
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        response = client.post(f"/projects/{project.id}/assessment")
    assert response.status_code == 502, response.text

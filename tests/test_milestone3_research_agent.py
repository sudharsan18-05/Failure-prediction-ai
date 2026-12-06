import importlib
from types import SimpleNamespace

from services import gemini_service
research_module = importlib.import_module("services.milestone3_agents.research_agent")
from services.milestone3_agents.graph import build_agent_graph
from services.milestone3_agents.research_agent import research_agent


def _market():
    return {
        "schema_version": "2.0",
        "market_analysis": {"summary": "", "growth_trends": {"summary": ""},
            "opportunities": [{"description": "Solar storage incentives create a clean energy opportunity.",
                               "evidence_status": "source_verified", "source_ids": ["S1"]}],
            "challenges": [],},
        "competitor_analysis": {"competitors": []},
        "domain_signals": {},
        "quality_metadata": {"sources": [{"source_id": "S1", "title": "Policy report",
            "publisher": "Example", "url": "https://example.org/policy", "accessed_at": "2026-12-03T00:00:00Z",
            "supporting_excerpt": "Solar storage incentives create a clean energy opportunity."}]},
    }


def test_research_answers_from_relevant_existing_v2_evidence(monkeypatch):
    monkeypatch.setattr(research_module, "research_question", lambda *_: pytest.fail("unexpected fallback"))
    result = research_agent("What opportunities exist in clean energy?", {}, _market())
    assert result.status == "complete"
    assert result.claims[0].source_ids == ["S1"]
    assert result.sources_used[0].url == "https://example.org/policy"


def test_irrelevant_existing_evidence_triggers_grounded_fallback(monkeypatch):
    monkeypatch.setattr(research_module, "research_question", lambda *_: "A licensing rule may apply.")
    result = research_agent("What regulations apply?", {}, _market())
    assert result.status == "ungrounded"
    assert result.claims == [] and result.sources_used == []
    assert "unverified" in result.answer


def test_fallback_rejects_nonexistent_source_ids_and_unsupported_claims(monkeypatch):
    monkeypatch.setattr(research_module, "research_question", lambda *_: "An unverified response.")
    result = research_agent("What regulations apply?", {}, None)
    assert result.status == "ungrounded"
    assert result.claims == [] and result.sources_used == []


def test_empty_or_failed_grounded_research_is_explicit(monkeypatch):
    monkeypatch.setattr(research_module, "research_question", lambda *_: " ")
    empty = research_agent("Who are competitors?", {}, None)
    assert empty.status == "error"
    monkeypatch.setattr(research_module, "research_question", lambda *_: (_ for _ in ()).throw(RuntimeError()))
    failed = research_agent("Who are competitors?", {}, None)
    assert failed.status == "error"


def test_research_helper_uses_ordinary_generation_without_search_tool(monkeypatch):
    response = SimpleNamespace(text="An answer from supplied context.")
    class Models:
        def generate_content(self, **kwargs):
            assert "tools" not in kwargs
            return response
    monkeypatch.setattr(gemini_service, "get_client", lambda: SimpleNamespace(models=Models()))
    result = gemini_service.research_question("What regulations apply?", {"industry": "energy"})
    assert result == "An answer from supplied context."


def test_graph_executes_research_route(monkeypatch):
    monkeypatch.setattr(research_module, "research_question", lambda *_: "An unverified policy answer.")
    result = build_agent_graph().invoke({"question": "What regulations apply?", "project_id": 1,
                                         "project_context": {}, "market_analysis": None})
    assert result["selected_agent"] == "research"
    assert result["agent_output"].status == "ungrounded"


import pytest

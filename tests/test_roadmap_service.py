import json
from types import SimpleNamespace

import pytest

from schemas_roadmap import RoadmapContent
from services import roadmap_service


def valid_roadmap():
    return {
        "summary": "A practical path from idea validation to a tested first release.",
        "phases": [
            {"title": "Validate the problem", "goal": "Confirm the intended users experience the stated problem.",
             "action_steps": ["Identify likely users", "Ask about their current difficulties"],
             "deliverable": "User validation notes", "completion_check": "The target problem is documented."},
            {"title": "Plan a first solution", "goal": "Choose a small solution scope suitable for the project.",
             "action_steps": ["List essential capabilities", "Review constraints and resources"],
             "deliverable": "First-version scope", "completion_check": "The initial scope is agreed."},
            {"title": "Build and test", "goal": "Create a version users can try and learn from.",
             "action_steps": ["Build the core workflow", "Test it with intended users"],
             "deliverable": "Tested first version", "completion_check": "Feedback and next changes are recorded."},
        ],
        "assumptions": [],
        "missing_information": [],
    }


def test_generate_roadmap_uses_project_context_and_validates_response(monkeypatch):
    response = SimpleNamespace(text=json.dumps(valid_roadmap()))

    class Models:
        def generate_content(self, **kwargs):
            assert kwargs["model"] == "gemini-test"
            assert "solar irrigation" in kwargs["contents"]
            assert "tools" not in kwargs
            return response

    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(roadmap_service, "get_client", lambda: SimpleNamespace(models=Models()))
    result, model = roadmap_service.generate_roadmap(
        {"project_name": "solar irrigation", "budget": None}, None
    )
    assert model == "gemini-test"
    assert len(result["phases"]) == 3
    assert RoadmapContent.model_validate(result)


def test_invalid_roadmap_response_is_reported(monkeypatch):
    monkeypatch.setattr(
        roadmap_service,
        "get_client",
        lambda: SimpleNamespace(models=SimpleNamespace(generate_content=lambda **_: SimpleNamespace(text="{}"))),
    )
    with pytest.raises(roadmap_service.RoadmapGenerationError) as error:
        roadmap_service.generate_roadmap({"project_name": "Example"})
    assert error.value.kind == "invalid_output"

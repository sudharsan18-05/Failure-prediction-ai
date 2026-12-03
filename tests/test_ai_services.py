import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from services.mitigation_service import (
    MitigationServiceError,
    generate_mitigations,
)
from services.recommendation_service import (
    RecommendationServiceError,
    generate_recommendations,
)
from tests.sample_data import (
    ASSESSMENT_DATA,
    MARKET_DATA,
    PROJECT_DATA,
)


def fake_client(response_text: str):
    return SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(
                text=response_text
            )
        )
    )


def recommendation_response() -> str:
    return json.dumps(
        {
            "summary": (
                "Launch a focused MVP for college students "
                "with strict cost control."
            ),
            "recommendations": [
                {
                    "title": "Build a focused MVP",
                    "category": "Project Improvement",
                    "priority": "High",
                    "problem": "The project has limited resources.",
                    "action": (
                        "Start with essential learning and progress "
                        "tracking features."
                    ),
                    "expected_outcome": (
                        "A functional product within the available runway."
                    ),
                },
                {
                    "title": "Validate student demand",
                    "category": "Business Strategy",
                    "priority": "High",
                    "problem": (
                        "Customer demand and pricing are not fully validated."
                    ),
                    "action": (
                        "Interview college students and test the "
                        "freemium pricing model."
                    ),
                    "expected_outcome": (
                        "Improved product-market and pricing validation."
                    ),
                },
                {
                    "title": "Control development expenses",
                    "category": "Financial",
                    "priority": "High",
                    "problem": "The project has a limited budget.",
                    "action": (
                        "Prioritize essential infrastructure and monitor "
                        "AI API usage."
                    ),
                    "expected_outcome": (
                        "The MVP remains within the available budget."
                    ),
                },
                {
                    "title": "Explore college partnerships",
                    "category": "Growth and Expansion",
                    "priority": "Medium",
                    "problem": (
                        "Direct customer acquisition may be expensive."
                    ),
                    "action": (
                        "Approach college placement cells and student "
                        "coding clubs after pilot validation."
                    ),
                    "expected_outcome": (
                        "Lower-cost customer acquisition and controlled growth."
                    ),
                },
            ],
            "execution_roadmap": [
                "Validate student requirements",
                "Build the MVP",
                "Run a college pilot",
                "Evaluate feedback before scaling",
            ],
            "assumptions": [
                "A focused MVP can be developed within six months."
            ],
            "missing_information": [
                "Detailed customer validation results"
            ],
        }
    )


def incomplete_recommendation_response() -> str:
    return json.dumps(
        {
            "summary": "Incomplete recommendation output.",
            "recommendations": [
                {
                    "title": "Build an MVP",
                    "category": "Project Improvement",
                    "priority": "High",
                    "problem": "Limited resources.",
                    "action": "Build essential features.",
                    "expected_outcome": "Lower initial cost.",
                }
            ],
            "execution_roadmap": [
                "Validate requirements",
                "Build MVP",
            ],
            "assumptions": [],
            "missing_information": [],
        }
    )


def mitigation_response() -> str:
    return json.dumps(
        {
            "mitigations": [
                {
                    "risk": "Limited development budget",
                    "category": "Financial",
                    "priority": "Low",
                    "priority_source": "AI suggested",
                    "strategy": "Use MVP-first development.",
                    "action_steps": [
                        "Prioritize essential features",
                        "Track development expenses",
                    ],
                    "expected_outcome": "Reduced initial spending.",
                    "success_metric": (
                        "MVP remains within the available budget."
                    ),
                },
                {
                    "risk": "High competition in online learning",
                    "category": "Competition",
                    "priority": "High",
                    "priority_source": "AI suggested",
                    "strategy": "Focus on a narrow student segment.",
                    "action_steps": [
                        "Validate student needs",
                        "Differentiate the product",
                    ],
                    "expected_outcome": (
                        "Clearer market positioning."
                    ),
                    "success_metric": (
                        "Pilot users identify a clear product advantage."
                    ),
                },
                {
                    "risk": "Insufficient technical expertise",
                    "category": "Technical",
                    "priority": "Medium",
                    "priority_source": "AI suggested",
                    "strategy": "Use mentorship and staged development.",
                    "action_steps": [
                        "Identify technical gaps",
                        "Seek technical guidance",
                    ],
                    "expected_outcome": (
                        "Fewer technical delivery problems."
                    ),
                    "success_metric": (
                        "Core MVP features pass technical testing."
                    ),
                },
            ]
        }
    )


def test_generate_recommendations_returns_valid_result():
    with patch(
        "services.recommendation_service.get_client",
        return_value=fake_client(recommendation_response()),
    ):
        result = generate_recommendations(
            PROJECT_DATA,
            ASSESSMENT_DATA,
            MARKET_DATA,
        )

    categories = {
        item["category"]
        for item in result["recommendations"]
    }

    assert result["summary"]
    assert len(result["recommendations"]) == 4
    assert categories == {
        "Project Improvement",
        "Business Strategy",
        "Financial",
        "Growth and Expansion",
    }
    assert result["recommendations"][0]["priority"] == "High"


def test_generate_recommendations_rejects_invalid_json():
    with patch(
        "services.recommendation_service.get_client",
        return_value=fake_client("not valid json"),
    ):
        with pytest.raises(RecommendationServiceError):
            generate_recommendations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )


def test_generate_recommendations_rejects_missing_category():
    with patch(
        "services.recommendation_service.get_client",
        return_value=fake_client(
            incomplete_recommendation_response()
        ),
    ):
        with pytest.raises(RecommendationServiceError):
            generate_recommendations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )


def test_generate_mitigations_covers_all_risks_and_sorts_priority():
    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client(mitigation_response()),
    ):
        result = generate_mitigations(
            PROJECT_DATA,
            ASSESSMENT_DATA,
            MARKET_DATA,
        )

    assert len(result["mitigations"]) == 3
    assert result["mitigations"][0]["priority"] == "High"
    assert result["mitigations"][1]["priority"] == "Medium"
    assert result["mitigations"][2]["priority"] == "Low"


def test_generate_mitigations_rejects_missing_risk():
    incomplete_response = json.dumps(
        {
            "mitigations": [
                {
                    "risk": "Limited development budget",
                    "category": "Financial",
                    "priority": "High",
                    "priority_source": "AI suggested",
                    "strategy": "Use MVP-first development.",
                    "action_steps": [
                        "Prioritize essential features"
                    ],
                    "expected_outcome": "Lower spending.",
                    "success_metric": (
                        "Spending stays within budget."
                    ),
                }
            ]
        }
    )

    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client(incomplete_response),
    ):
        with pytest.raises(MitigationServiceError):
            generate_mitigations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )


def test_generate_mitigations_returns_empty_for_valid_no_risks():
    assessment_without_risks = {
        **ASSESSMENT_DATA,
        "risk": {
            **ASSESSMENT_DATA["risk"],
            "factors": [],
        },
    }

    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client(
            json.dumps({"mitigations": []})
        ),
    ):
        result = generate_mitigations(
            PROJECT_DATA,
            assessment_without_risks,
            MARKET_DATA,
        )

    assert result == {"mitigations": []}
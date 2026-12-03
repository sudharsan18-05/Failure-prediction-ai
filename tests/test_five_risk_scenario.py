import json
from types import SimpleNamespace
from unittest.mock import patch

from services.mitigation_service import generate_mitigations
from tests.sample_data import (
    MARKET_DATA,
    PROJECT_DATA,
)


FIVE_RISK_ASSESSMENT = {
    "risk": {
        "score": 75,
        "level": "high",
        "factors": [
            "Limited development budget",
            "High market competition",
            "Insufficient technical expertise",
            "Low customer awareness",
            "High AI infrastructure costs",
        ],
        "explanation": (
            "The project faces financial, market, technical, "
            "customer adoption, and infrastructure risks."
        ),
    },
    "swot": {
        "strengths": [
            "Personalized learning",
            "AI-powered automation",
        ],
        "weaknesses": [
            "Limited funding",
            "Small development team",
        ],
        "opportunities": [
            "College partnerships",
            "Pilot programs",
        ],
        "threats": [
            "Established competitors",
            "Increasing API expenses",
        ],
    },
    "feasibility": {
        "score": 65,
        "verdict": "feasible_with_conditions",
        "explanation": (
            "The project is feasible if it launches with a focused MVP."
        ),
        "constraints": [
            "Limited funding",
            "Small development team",
        ],
    },
    "missing_information": [
        "Detailed customer validation results",
        "Verified competitor data",
    ],
    "assumptions": [
        "A focused MVP can be developed within six months",
    ],
}


def fake_client(response_text: str):
    return SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(
                text=response_text
            )
        )
    )


def five_risk_response() -> str:
    risks = FIVE_RISK_ASSESSMENT["risk"]["factors"]

    mitigations = [
        {
            "risk": risks[0],
            "category": "Financial",
            "priority": "High",
            "priority_source": "AI suggested",
            "strategy": "Use MVP-first development.",
            "action_steps": [
                "Prioritize essential features",
                "Track project expenses",
            ],
            "expected_outcome": (
                "Controlled spending during development."
            ),
            "success_metric": (
                "Core product remains within the available budget."
            ),
        },
        {
            "risk": risks[1],
            "category": "Competition",
            "priority": "High",
            "priority_source": "AI suggested",
            "strategy": "Focus on a specific student segment.",
            "action_steps": [
                "Define a clear value proposition",
                "Validate the target audience",
            ],
            "expected_outcome": (
                "Improved differentiation from established platforms."
            ),
            "success_metric": (
                "Target students recognize the product's unique value."
            ),
        },
        {
            "risk": risks[2],
            "category": "Technical",
            "priority": "High",
            "priority_source": "AI suggested",
            "strategy": "Use staged development and technical mentorship.",
            "action_steps": [
                "Identify technical gaps",
                "Seek guidance from technical mentors",
            ],
            "expected_outcome": (
                "Fewer technical blockers during MVP development."
            ),
            "success_metric": (
                "Core features pass technical testing."
            ),
        },
        {
            "risk": risks[3],
            "category": "Market",
            "priority": "Medium",
            "priority_source": "AI suggested",
            "strategy": "Validate demand through focused pilot programs.",
            "action_steps": [
                "Engage target college students",
                "Collect pilot feedback",
            ],
            "expected_outcome": (
                "Better understanding of customer demand."
            ),
            "success_metric": (
                "Pilot feedback confirms the target problem is relevant."
            ),
        },
        {
            "risk": risks[4],
            "category": "Financial",
            "priority": "Medium",
            "priority_source": "AI suggested",
            "strategy": "Monitor and optimize AI infrastructure usage.",
            "action_steps": [
                "Track API usage",
                "Use affordable infrastructure options",
            ],
            "expected_outcome": (
                "Reduced risk of unexpected infrastructure expenses."
            ),
            "success_metric": (
                "AI usage remains controlled during the pilot."
            ),
        },
    ]

    return json.dumps({"mitigations": mitigations})


def test_all_five_risks_receive_mitigations():
    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client(five_risk_response()),
    ):
        result = generate_mitigations(
            PROJECT_DATA,
            FIVE_RISK_ASSESSMENT,
            MARKET_DATA,
        )

    returned_risks = {
        item["risk"]
        for item in result["mitigations"]
    }

    expected_risks = set(
        FIVE_RISK_ASSESSMENT["risk"]["factors"]
    )

    assert len(result["mitigations"]) == 5
    assert returned_risks == expected_risks
    assert result["mitigations"][0]["priority"] == "High"
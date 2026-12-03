import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from routers.milestone3 import build_assessment_data
from services.mitigation_service import generate_mitigations


def _risk_category(*, score=None, status="insufficient_information"):
    return {
        "score": score,
        "status": status,
        "risk_level": "unknown" if score is None else "moderate",
        "explanation": "The available evidence is limited.",
        "key_factors": ["Evidence coverage is limited."],
        "evidence_refs": ["M1"] if score is not None else [],
        "missing_information": [] if score is not None else ["More evidence"],
    }


def v2_assessment_payload():
    categories = {
        "financial": _risk_category(score=60, status="assessed"),
        "market": _risk_category(score=55, status="partially_assessed"),
        "technical": _risk_category(),
        "operational": _risk_category(),
        "execution": _risk_category(),
    }

    return {
        "schema_version": "2.0",
        "project_id": 8,
        "generated_at": "2026-12-03T00:00:00Z",
        "risk_assessment": {
            "overall_risk_score": None,
            "risk_level": "unknown",
            "categories": categories,
            "key_risk_factors": ["Evidence coverage is limited."],
            "scoring_coverage_pct": 20.0,
        },
        "feasibility": {
            "feasibility_score": None,
            "feasibility_level": "unknown",
            "assessment_metrics": {
                "financial_sustainability": {
                    "score": None,
                    "status": "insufficient_information",
                    "explanation": "More evidence is required.",
                    "evidence_refs": [],
                    "missing_information": ["Budget"],
                },
                "team_capability": {
                    "score": None,
                    "status": "insufficient_information",
                    "explanation": "More evidence is required.",
                    "evidence_refs": [],
                    "missing_information": ["Team information"],
                },
                "competitive_advantage": {
                    "score": None,
                    "status": "insufficient_information",
                    "explanation": "More evidence is required.",
                    "evidence_refs": [],
                    "missing_information": ["Competitor evidence"],
                },
                "resource_availability": {
                    "score": None,
                    "status": "insufficient_information",
                    "explanation": "More evidence is required.",
                    "evidence_refs": [],
                    "missing_information": ["Resource information"],
                },
            },
            "scoring_coverage_pct": 0.0,
            "aggregation_note": "Insufficient information.",
        },
        "success_prediction": {
            "success_probability": None,
            "label": "unknown",
            "interpretation": "heuristic_not_calibrated_probability",
            "calibrated": False,
            "explanation": "A calibrated probability is not available.",
            "coverage_status": "insufficient_information",
        },
        "swot_analysis": {
            "strengths": [],
            "weaknesses": [],
            "opportunities": [],
            "threats": [],
        },
        "missing_information": ["Budget"],
        "assumptions": [],
        "assessment_metadata": {
            "scoring_version": "1.0",
            "market_analysis_schema_version": "2.0",
            "evidence_coverage": "low",
            "calibrated_probability_available": False,
        },
    }


def test_build_assessment_data_preserves_v2_categories_and_evidence():
    assessment = SimpleNamespace(
        id=19,
        created_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
        result_json=v2_assessment_payload(),
    )

    result = build_assessment_data(assessment)

    assert result["assessment_id"] == 19
    assert result["risk_assessment"]["categories"]["financial"]["score"] == 60
    assert result["risk_assessment"]["categories"]["financial"]["evidence_refs"] == ["M1"]
    assert result["risk_assessment"]["categories"]["technical"]["status"] == (
        "insufficient_information"
    )
    assert result["feasibility"]["assessment_metrics"]


def mitigation_response():
    return json.dumps(
        {
            "mitigations": [
                {
                    "risk": risk,
                    "category": "Operational",
                    "priority": "Medium",
                    "priority_source": "AI suggested",
                    "strategy": "Collect the missing evidence before committing resources.",
                    "action_steps": ["Document the gap", "Review it with the team"],
                    "expected_outcome": "The risk is better understood.",
                    "success_metric": "The missing evidence is documented and reviewed.",
                }
                for risk in (
                    "financial",
                    "market",
                    "technical",
                    "operational",
                    "execution",
                )
            ]
        }
    )


def test_v2_mitigations_cover_category_keys():
    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(
                text=mitigation_response()
            )
        )
    )

    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client,
    ):
        result = generate_mitigations(
            project_data={"project_name": "Example"},
            assessment_data=v2_assessment_payload(),
            market_data={},
        )

    assert {item["risk"] for item in result["mitigations"]} == {
        "financial",
        "market",
        "technical",
        "operational",
        "execution",
    }

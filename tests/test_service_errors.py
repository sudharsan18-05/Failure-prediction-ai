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


def test_recommendation_timeout_is_classified():
    with patch(
        "services.recommendation_service.get_client",
        side_effect=TimeoutError(),
    ):
        with pytest.raises(
            RecommendationServiceError
        ) as error:
            generate_recommendations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )

    assert error.value.kind == "timeout"


def test_recommendation_missing_configuration_is_classified():
    with patch(
        "services.recommendation_service.get_client",
        side_effect=RuntimeError(
            "GEMINI_API_KEY is not set. Add it to .env."
        ),
    ):
        with pytest.raises(
            RecommendationServiceError
        ) as error:
            generate_recommendations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )

    assert error.value.kind == "configuration"


def test_mitigation_empty_response_is_classified():
    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client(""),
    ):
        with pytest.raises(
            MitigationServiceError
        ) as error:
            generate_mitigations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )

    assert error.value.kind == "empty_response"


def test_mitigation_invalid_json_is_classified():
    with patch(
        "services.mitigation_service.get_client",
        return_value=fake_client("invalid json"),
    ):
        with pytest.raises(
            MitigationServiceError
        ) as error:
            generate_mitigations(
                PROJECT_DATA,
                ASSESSMENT_DATA,
                MARKET_DATA,
            )

    assert error.value.kind == "invalid_json"
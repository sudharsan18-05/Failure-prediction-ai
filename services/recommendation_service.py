import json
import os
from typing import Any, Mapping

from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError

from schemas_recommendations import RecommendationResult
from services.gemini_service import get_client
from services.recommendation_prompts import build_recommendation_prompt


REQUIRED_RECOMMENDATION_CATEGORIES = {
    "Project Improvement",
    "Business Strategy",
    "Financial",
    "Growth and Expansion",
}


class RecommendationServiceError(RuntimeError):
    """Raised when recommendation generation fails."""

    def __init__(
        self,
        message: str,
        *,
        kind: str = "unknown",
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


def _to_dict(data: Any) -> dict[str, Any]:
    if hasattr(data, "model_dump"):
        return data.model_dump()

    if isinstance(data, Mapping):
        return dict(data)

    raise TypeError(
        "AI service input must be a dictionary or Pydantic model"
    )


def _parse_response(response: Any) -> RecommendationResult:
    response_text = getattr(response, "text", None)

    if not response_text:
        raise RecommendationServiceError(
            "Gemini returned an empty recommendation response.",
            kind="empty_response",
        )

    try:
        raw_data = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise RecommendationServiceError(
            "Gemini returned invalid JSON for recommendations.",
            kind="invalid_json",
        ) from exc

    try:
        return RecommendationResult.model_validate(raw_data)
    except ValidationError as exc:
        raise RecommendationServiceError(
            "Gemini recommendation output failed validation.",
            kind="schema_validation",
        ) from exc


def _validate_recommendation_coverage(
    result: RecommendationResult,
) -> None:
    returned_categories = {
        item.category
        for item in result.recommendations
    }

    missing_categories = (
        REQUIRED_RECOMMENDATION_CATEGORIES - returned_categories
    )

    if missing_categories:
        missing = ", ".join(sorted(missing_categories))

        raise RecommendationServiceError(
            "Recommendation category coverage failed. "
            f"Missing categories: {missing}",
            kind="business_validation",
        )


def _classify_api_error(exc: APIError) -> str:
    status_code = getattr(exc, "code", None)

    if status_code in {401, 403}:
        return "authentication"

    if status_code == 429:
        return "rate_limit"

    if status_code in {408, 504}:
        return "timeout"

    return "api_error"


def generate_recommendations(
    project_data: Any,
    assessment_data: Any,
    market_data: Any,
) -> dict[str, Any]:
    """
    Generate validated strategic recommendations.

    Inputs may be dictionaries or Pydantic models.
    The returned dictionary is JSON-serializable.

    RecommendationServiceError.kind may contain:

    - configuration
    - timeout
    - authentication
    - rate_limit
    - api_error
    - generation_error
    - empty_response
    - invalid_json
    - schema_validation
    - business_validation
    """
    project_context = _to_dict(project_data)
    assessment_context = _to_dict(assessment_data)
    market_context = _to_dict(market_data)

    prompt = build_recommendation_prompt(
        project_data=project_context,
        assessment_data=assessment_context,
        market_data=market_context,
    )

    model_name = os.getenv(
        "GEMINI_MODEL",
        "gemini-3.5-flash-lite",
    )

    try:
        response = get_client().models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json",
                response_schema=RecommendationResult,
            ),
        )
    except TimeoutError as exc:
        raise RecommendationServiceError(
            "Recommendation generation timed out.",
            kind="timeout",
        ) from exc
    except APIError as exc:
        status_code = getattr(exc, "code", None)
        error_kind = _classify_api_error(exc)

        raise RecommendationServiceError(
            "Gemini recommendation request failed.",
            kind=error_kind,
            status_code=status_code,
        ) from exc
    except RuntimeError as exc:
        if "GEMINI_API_KEY" in str(exc):
            raise RecommendationServiceError(
                "Gemini API configuration is missing.",
                kind="configuration",
            ) from exc

        raise RecommendationServiceError(
            "Recommendation generation failed.",
            kind="generation_error",
        ) from exc
    except Exception as exc:
        raise RecommendationServiceError(
            "Recommendation generation failed.",
            kind="generation_error",
        ) from exc

    validated_result = _parse_response(response)
    _validate_recommendation_coverage(validated_result)

    return validated_result.model_dump()
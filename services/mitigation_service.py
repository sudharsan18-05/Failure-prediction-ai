import json
import os
from typing import Any, Mapping

from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError

from schemas_recommendations import MitigationResult
from services.gemini_service import get_client
from services.recommendation_prompts import build_mitigation_prompt


class MitigationServiceError(RuntimeError):
    """Raised when mitigation generation fails."""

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


def _extract_risks(
    assessment_data: dict[str, Any],
) -> list[str]:
    v2_risk_data = assessment_data.get("risk_assessment")
    if v2_risk_data is not None:
        if not isinstance(v2_risk_data, dict):
            raise MitigationServiceError(
                "Assessment V2 risk data has an invalid structure.",
                kind="invalid_assessment",
            )

        categories = v2_risk_data.get("categories")
        if not isinstance(categories, dict):
            raise MitigationServiceError(
                "Assessment V2 risk categories are missing.",
                kind="missing_risk_categories",
            )

        risks = [str(category).strip() for category in categories]
        if any(not risk for risk in risks):
            raise MitigationServiceError(
                "Assessment V2 contains an empty risk category.",
                kind="invalid_risk_categories",
            )

        normalized_risks = [risk.casefold() for risk in risks]
        if len(normalized_risks) != len(set(normalized_risks)):
            raise MitigationServiceError(
                "Assessment V2 contains duplicate risk categories.",
                kind="duplicate_risks",
            )

        return risks

    if "risk" not in assessment_data:
        raise MitigationServiceError(
            "Assessment risk data is missing.",
            kind="missing_assessment",
        )

    risk_data = assessment_data["risk"]

    if not isinstance(risk_data, dict):
        raise MitigationServiceError(
            "Assessment risk data has an invalid structure.",
            kind="invalid_assessment",
        )

    if "factors" not in risk_data:
        raise MitigationServiceError(
            "Assessment risk factors are missing.",
            kind="missing_risk_factors",
        )

    factors = risk_data["factors"]

    if not isinstance(factors, list):
        raise MitigationServiceError(
            "Assessment risk factors must be a list.",
            kind="invalid_risk_factors",
        )

    if not factors:
        return []

    risks = [str(risk).strip() for risk in factors]

    if any(not risk for risk in risks):
        raise MitigationServiceError(
            "Assessment contains an empty risk factor.",
            kind="invalid_risk_factors",
        )

    normalized_risks = [
        risk.casefold()
        for risk in risks
    ]

    if len(normalized_risks) != len(set(normalized_risks)):
        raise MitigationServiceError(
            "Assessment contains duplicate risk factors.",
            kind="duplicate_risks",
        )

    return risks


def _parse_response(response: Any) -> MitigationResult:
    response_text = getattr(response, "text", None)

    if response_text is None:
        raise MitigationServiceError(
            "Gemini returned an empty mitigation response.",
            kind="empty_response",
        )

    if not response_text.strip():
        raise MitigationServiceError(
            "Gemini returned an empty mitigation response.",
            kind="empty_response",
        )

    try:
        raw_data = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise MitigationServiceError(
            "Gemini returned invalid JSON for mitigations.",
            kind="invalid_json",
        ) from exc

    try:
        return MitigationResult.model_validate(raw_data)
    except ValidationError as exc:
        raise MitigationServiceError(
            "Gemini mitigation output failed validation.",
            kind="schema_validation",
        ) from exc


def _validate_risk_coverage(
    supplied_risks: list[str],
    mitigations: MitigationResult,
) -> None:
    supplied = [
        risk.casefold()
        for risk in supplied_risks
    ]

    returned = [
        item.risk.strip().casefold()
        for item in mitigations.mitigations
    ]

    if len(returned) != len(set(returned)):
        raise MitigationServiceError(
            "Gemini returned duplicate mitigation risks.",
            kind="business_validation",
        )

    if set(returned) != set(supplied):
        missing = sorted(set(supplied) - set(returned))
        extra = sorted(set(returned) - set(supplied))

        details = []

        if missing:
            details.append(f"missing risks: {missing}")

        if extra:
            details.append(f"unrelated risks: {extra}")

        raise MitigationServiceError(
            "Mitigation coverage validation failed: "
            + "; ".join(details),
            kind="business_validation",
        )


def _sort_mitigations(
    result: MitigationResult,
) -> MitigationResult:
    priority_order = {
        "High": 0,
        "Medium": 1,
        "Low": 2,
    }

    result.mitigations.sort(
        key=lambda item: priority_order[item.priority]
    )

    return result


def _classify_api_error(exc: APIError) -> str:
    status_code = getattr(exc, "code", None)

    if status_code in {401, 403}:
        return "authentication"

    if status_code == 429:
        return "rate_limit"

    if status_code in {408, 504}:
        return "timeout"

    return "api_error"


def generate_mitigations(
    project_data: Any,
    assessment_data: Any,
    market_data: Any,
) -> dict[str, Any]:
    """
    Generate validated risk mitigations.

    Inputs may be dictionaries or Pydantic models.
    The returned dictionary is JSON-serializable.

    MitigationServiceError.kind may contain:

    - missing_assessment
    - invalid_assessment
    - missing_risk_factors
    - invalid_risk_factors
    - missing_risk_categories
    - invalid_risk_categories
    - duplicate_risks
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

    supplied_risks = _extract_risks(assessment_context)

    prompt = build_mitigation_prompt(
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
                response_schema=MitigationResult,
            ),
        )
    except TimeoutError as exc:
        raise MitigationServiceError(
            "Mitigation generation timed out.",
            kind="timeout",
        ) from exc
    except APIError as exc:
        status_code = getattr(exc, "code", None)
        error_kind = _classify_api_error(exc)

        raise MitigationServiceError(
            "Gemini mitigation request failed.",
            kind=error_kind,
            status_code=status_code,
        ) from exc
    except RuntimeError as exc:
        if "GEMINI_API_KEY" in str(exc):
            raise MitigationServiceError(
                "Gemini API configuration is missing.",
                kind="configuration",
            ) from exc

        raise MitigationServiceError(
            "Mitigation generation failed.",
            kind="generation_error",
        ) from exc
    except Exception as exc:
        raise MitigationServiceError(
            "Mitigation generation failed.",
            kind="generation_error",
        ) from exc

    validated_result = _parse_response(response)
    _validate_risk_coverage(
        supplied_risks,
        validated_result,
    )
    validated_result = _sort_mitigations(validated_result)

    return validated_result.model_dump()

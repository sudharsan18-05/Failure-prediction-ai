import json
import logging
import os
from typing import Any

from google.genai import types
from google.genai.errors import APIError
from pydantic import ValidationError

from schemas_roadmap import RoadmapContent
from services.gemini_service import get_client


logger = logging.getLogger(__name__)


class RoadmapGenerationError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        kind: str = "generation_error",
        status_code: int | None = None,
    ):
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


def build_roadmap_prompt(
    project_data: dict[str, Any],
    assessment_data: dict[str, Any] | None,
) -> str:
    project_json = json.dumps(
        project_data,
        ensure_ascii=False,
        indent=2,
        default=str,
    )
    assessment_json = json.dumps(
        assessment_data or {"status": "not_available"},
        ensure_ascii=False,
        indent=2,
        default=str,
    )

    return f"""
Create a short, practical roadmap that helps the user move this project forward.

Use the supplied information. The project may be a business idea, college project,
startup, community project, product, service, or another type of project.
Do not assume it is a software project.

PROJECT INFORMATION:
{project_json}

ASSESSMENT INFORMATION:
{assessment_json}

Instructions:
- Create 3 to 5 steps in the order the user should do them.
- Make every step specific to this project and understandable to a beginner.
- Give each step a short title of 2 to 6 words.
- Write one short sentence for the goal.
- Give 2 or 3 actions. Start each action with a clear verb, such as "Ask",
  "List", "Build", "Contact", or "Test".
- Keep each action to one short sentence.
- State the result the user should have after each step.
- Explain simply how the user can tell the step is done.
- Adapt the actions to the project type, stage, users, team, budget, and timeline
  only when that information was provided.
- Do not invent percentages, deadlines, costs, customer numbers, market facts,
  or guarantees.
- Do not turn every missing assessment detail into a roadmap task. Include only
  missing details that the user needs to make progress.
- Put reasonable assumptions in "assumptions". Do not present assumptions as facts.
- Return only valid JSON. Do not include Markdown fences or extra text.

Use this JSON structure and these exact field names:
{{
  "summary": "One short sentence explaining the roadmap.",
  "phases": [
    {{
      "title": "Short step title",
      "goal": "One short sentence describing the goal.",
      "action_steps": [
        "One practical action.",
        "Another practical action."
      ],
      "deliverable": "The result or item the user will have.",
      "completion_check": "A simple check showing this step is done."
    }}
  ],
  "assumptions": [],
  "missing_information": []
}}
"""


def _is_timeout_error(exc: BaseException) -> bool:
    timeout_names = {
        "TimeoutException",
        "ConnectTimeout",
        "ReadTimeout",
        "WriteTimeout",
        "PoolTimeout",
    }
    return (
        isinstance(exc, TimeoutError)
        or exc.__class__.__name__ in timeout_names
    )


def generate_roadmap(
    project_data: dict[str, Any],
    assessment_data: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str]:
    model_name = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    prompt = build_roadmap_prompt(project_data, assessment_data)

    try:
        response = get_client().models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.3,
                response_mime_type="application/json",
            ),
        )
    except APIError as exc:
        code = getattr(exc, "code", None)

        if code in {408, 504}:
            raise RoadmapGenerationError(
                "Roadmap generation timed out.",
                kind="timeout",
                status_code=code,
            ) from exc

        if code in {401, 403}:
            kind = "authentication"
        elif code == 429:
            kind = "rate_limit"
        else:
            kind = "api_error"

        logger.exception("Gemini roadmap request failed.")
        raise RoadmapGenerationError(
            "Gemini could not generate the roadmap.",
            kind=kind,
            status_code=code,
        ) from exc

    except Exception as exc:
        if _is_timeout_error(exc):
            raise RoadmapGenerationError(
                "Roadmap generation timed out.",
                kind="timeout",
            ) from exc

        if "GEMINI_API_KEY" in str(exc):
            raise RoadmapGenerationError(
                "Gemini API configuration is missing.",
                kind="configuration",
            ) from exc

        logger.exception("Roadmap generation failed.")
        raise RoadmapGenerationError(
            "Roadmap generation failed."
        ) from exc

    response_text = (response.text or "").strip()

    try:
        raw = json.loads(response_text)
        validated = RoadmapContent.model_validate(raw)
    except (json.JSONDecodeError, ValidationError, TypeError, ValueError) as exc:
        logger.error("Roadmap response validation failed: %s", exc)
        logger.error("Gemini roadmap response text: %r", response_text)
        raise RoadmapGenerationError(
            "Gemini returned a roadmap with an invalid format.",
            kind="invalid_output",
        ) from exc

    return validated.model_dump(mode="json"), model_name
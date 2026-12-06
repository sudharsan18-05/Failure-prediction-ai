from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class AgentQuestionRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    question: str = Field(
        ...,
        min_length=1,
        max_length=4000,
    )


class AgentQuestionResponse(BaseModel):
    project_id: int
    assessment_id: int
    market_analysis_id: int

    selected_agent: Literal[
        "finance",
        "research",
        "what_if",
    ] | None = None

    status: Literal[
        "complete",
        "ungrounded",
        "ambiguous",
        "error",
    ]

    validation_status: str | None = None

    # Preserve the selected agent's existing output structure.
    result: dict[str, Any] | None = None

    errors: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)

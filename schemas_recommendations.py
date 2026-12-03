from typing import Literal

from pydantic import BaseModel, Field


RecommendationCategory = Literal[
    "Project Improvement",
    "Business Strategy",
    "Financial",
    "Growth and Expansion",
]

Priority = Literal["High", "Medium", "Low"]

MitigationCategory = Literal[
    "Financial",
    "Market",
    "Technical",
    "Operational",
    "Regulatory",
    "Competition",
    "Other",
]


class RecommendationItem(BaseModel):
    title: str = Field(..., min_length=1)
    category: RecommendationCategory
    priority: Priority
    problem: str = Field(..., min_length=1)
    action: str = Field(..., min_length=1)
    expected_outcome: str = Field(..., min_length=1)


class RecommendationResult(BaseModel):
    summary: str = Field(..., min_length=1)
    recommendations: list[RecommendationItem] = Field(
        ..., min_length=1
    )
    execution_roadmap: list[str] = Field(..., min_length=1)
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class MitigationItem(BaseModel):
    risk: str = Field(..., min_length=1)
    category: MitigationCategory
    priority: Priority
    priority_source: Literal["Assessment", "AI suggested"]
    strategy: str = Field(..., min_length=1)
    action_steps: list[str] = Field(..., min_length=1)
    expected_outcome: str = Field(..., min_length=1)
    success_metric: str = Field(..., min_length=1)


class MitigationResult(BaseModel):
    mitigations: list[MitigationItem] = Field(
        default_factory=list
    )
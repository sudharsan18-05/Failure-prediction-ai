from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


RoadmapStatus = Literal["planned", "in_progress", "completed", "blocked"]


class RoadmapPhase(BaseModel):
    # Ignore extra fields Gemini may include.
    model_config = ConfigDict(extra="ignore")

    title: str
    goal: str
    action_steps: list[str]
    deliverable: str
    completion_check: str


class RoadmapContent(BaseModel):
    # Ignore extra fields Gemini may include.
    model_config = ConfigDict(extra="ignore")

    summary: str
    phases: list[RoadmapPhase]
    assumptions: list[str] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)


class RoadmapStepStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: RoadmapStatus


class RoadmapStepResponse(BaseModel):
    id: int
    order: int
    task: str
    status: RoadmapStatus


class ProjectRoadmapResponse(BaseModel):
    id: int
    project_id: int
    assessment_id: int | None = None
    model_used: str
    generated_at: datetime
    roadmap: RoadmapContent
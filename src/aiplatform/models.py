"""Models for jobs, result summaries and the cross-tool workflows."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

JobState = Literal["queued", "running", "done", "failed"]
TextFormat = Literal["markdown", "text", "python"]


class Summary(BaseModel):
    """The same view of any tool's result: what it made, how good it is, the text."""

    tool: str
    title: str
    score: int | None = None
    ready: bool | None = None
    text: str = ""
    text_format: TextFormat = "text"
    stats: dict[str, str] = Field(default_factory=dict)


class ProgressLine(BaseModel):
    at: float
    message: str


class Job(BaseModel):
    id: str
    tool: str
    title: str
    state: JobState = "queued"
    created: float
    started: float | None = None
    finished: float | None = None
    progress: list[ProgressLine] = Field(default_factory=list)
    request: dict[str, Any] = Field(default_factory=dict)
    result: dict[str, Any] | None = None
    summary: Summary | None = None
    error: str = ""

    @property
    def seconds(self) -> float | None:
        if self.started is None:
            return None
        return round((self.finished or self.started) - self.started, 1)


# -- workflows -------------------------------------------------------------------------


class LaunchKitRequest(BaseModel):
    """One topic in, a blog post, a LinkedIn post that promotes it and an email that
    announces it out."""

    topic: str = Field(min_length=3, max_length=300)
    audience: str = Field(default="beginners", max_length=120)
    keywords: list[str] = Field(default_factory=list, max_length=10)
    target_words: int = Field(default=900, ge=400, le=3000)
    email_to: str = Field(default="my newsletter subscribers", max_length=120,
                          description="Who the announcement email is for")
    sender_name: str = Field(default="", max_length=80)
    review: bool = True

    @field_validator("topic", "audience", "email_to", "sender_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()


class AppLaunchRequest(BaseModel):
    """An app idea in, a tested app and a LinkedIn post that shows it off out."""

    idea: str = Field(min_length=5, max_length=600)
    features: list[str] = Field(default_factory=list, max_length=8)
    fix_rounds: int = Field(default=3, ge=0, le=6)
    review: bool = True


class StepResult(BaseModel):
    tool: str
    ok: bool
    summary: Summary | None = None
    result: dict[str, Any] | None = None
    error: str = ""


class WorkflowResult(BaseModel):
    workflow: str
    steps: list[StepResult]

    def step(self, tool: str) -> StepResult | None:
        return next((s for s in self.steps if s.tool == tool), None)

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class JobState(StrEnum):
    queued = "queued"
    running = "running"
    waiting_confirmation = "waiting_confirmation"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class Step(BaseModel):
    step_id: str
    agent_id: str
    action: str
    input: dict[str, Any] = Field(default_factory=dict)
    dependencies: list[str] = Field(default_factory=list)
    status: JobState = JobState.queued
    result: dict[str, Any] | None = None
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    verification: dict[str, Any] | None = None
    retry_count: int = 0
    run_ref: str | None = None


class AgentMessage(BaseModel):
    message_id: str = Field(default_factory=lambda: str(uuid4()))
    task_id: str
    sender: str
    receiver: str
    message_type: str
    payload: dict[str, Any]
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    status: str = "delivered"


class Plan(BaseModel):
    steps: list[Step]


class Job(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid4()))
    kind: str
    state: JobState = JobState.queued
    progress: int = 0
    steps: list[Step] = Field(default_factory=list)
    result: dict[str, Any] | None = None
    error: str | None = None
    interrupt: dict[str, Any] | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class RunRequest(BaseModel):
    kind: str
    input: dict[str, Any] = Field(default_factory=dict)


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    category: str | None = None


class ExtractRequest(BaseModel):
    text: str = Field(min_length=1, max_length=30000)
    source_id: str | None = None


class ErrorResponse(BaseModel):
    error: dict[str, str]

# app/models.py — thêm cost tracking + script storage
from pydantic import BaseModel, Field
from typing import Optional, Literal
from enum import Enum
from datetime import datetime
import uuid


class JobStatus(str, Enum):
    PENDING    = "pending"
    SCRIPT_GEN = "script_gen"
    VISUAL_GEN = "visual_gen"
    AUDIO_GEN  = "audio_gen"
    RENDERING  = "rendering"
    COMPLETED  = "completed"
    FAILED     = "failed"


class CostInfo(BaseModel):
    """Track LLM usage và cost per job."""
    total_input_tokens: int = 0
    total_output_tokens: int = 0
    llm_calls: int = 0
    claude_calls: int = 0
    gemini_calls: int = 0
    # $3/M input + $15/M output cho claude-opus-4-6
    cost_usd: float = 0.0

    def add_call(self, provider: str, input_tokens: int, output_tokens: int):
        self.total_input_tokens += input_tokens
        self.total_output_tokens += output_tokens
        self.llm_calls += 1
        if provider == "claude":
            self.claude_calls += 1
            self.cost_usd += (input_tokens * 3 + output_tokens * 15) / 1_000_000
        elif provider == "gemini":
            self.gemini_calls += 1
            # Gemini 2.0 Flash: $0.075/M input + $0.30/M output
            self.cost_usd += (input_tokens * 0.075 + output_tokens * 0.30) / 1_000_000


class VideoJobCreate(BaseModel):
    concept: str = Field(..., min_length=5, max_length=300)
    language: str = Field(default="en")
    level: Literal["simple", "high_school", "university"] = "high_school"
    callback_url: Optional[str] = None   # webhook khi xong


class VideoJob(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    concept: str
    language: str = "en"
    level: str = "high_school"
    status: JobStatus = JobStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
    completed_at: Optional[datetime] = None
    artifact_path: Optional[str] = None
    error: Optional[str] = None
    progress_note: Optional[str] = None
    callback_url: Optional[str] = None

    # Cost tracking
    cost: CostInfo = Field(default_factory=CostInfo)

    # Script storage — để GET /videos/{id}/script trả về
    script: Optional[dict] = None

    def update_status(self, status: JobStatus, note: str = None):
        self.status = status
        self.updated_at = datetime.utcnow()
        if note:
            self.progress_note = note
        if status == JobStatus.COMPLETED:
            self.completed_at = datetime.utcnow()


class VideoJobResponse(BaseModel):
    id: str
    concept: str
    language: str
    level: str
    status: JobStatus
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime]
    progress_note: Optional[str]
    error: Optional[str]
    download_url: Optional[str]
    cost: Optional[CostInfo] = None


class ScriptResponse(BaseModel):
    job_id: str
    concept: str
    script: dict
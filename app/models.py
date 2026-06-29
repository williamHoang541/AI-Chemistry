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

class VideoJobCreate(BaseModel):
    concept: str = Field(..., min_length=5, max_length=300)
    language: str = Field(default="en")
    level: Literal["simple","high_school","university"] = "high_school"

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

    def update_status(self, status: JobStatus, note: str = None):
        self.status = status
        self.updated_at = datetime.utcnow()
        if note: self.progress_note = note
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
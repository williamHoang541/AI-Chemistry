from typing import Dict, Optional
from app.models import VideoJob, JobStatus

class JobStore:
    def __init__(self):
        self._jobs: Dict[str, VideoJob] = {}
        self._metrics = {"total_created":0,"total_completed":0,
                         "total_failed":0,"cache_hits":0}

    def create(self, concept: str, language="en", level="high_school") -> VideoJob:
        job = VideoJob(concept=concept, language=language, level=level)
        self._jobs[job.id] = job
        self._metrics["total_created"] += 1
        return job

    def get(self, job_id: str) -> Optional[VideoJob]:
        return self._jobs.get(job_id)

    def list_all(self) -> list[VideoJob]:
        return sorted(self._jobs.values(),
                      key=lambda j: j.created_at, reverse=True)

    def update(self, job: VideoJob) -> VideoJob:
        self._jobs[job.id] = job
        if job.status == JobStatus.COMPLETED:
            self._metrics["total_completed"] += 1
        elif job.status == JobStatus.FAILED:
            self._metrics["total_failed"] += 1
        return job

    def metrics(self) -> dict:
        jobs = list(self._jobs.values())
        running = sum(1 for j in jobs if j.status not in
                      (JobStatus.COMPLETED, JobStatus.FAILED))
        return {**self._metrics, "currently_running": running,
                "total_jobs": len(jobs)}

store = JobStore()
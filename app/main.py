from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from app.models import VideoJobCreate, VideoJobResponse, JobStatus
from app.store import store
from app.config import settings
from app.exceptions import validation_exception_handler, generic_exception_handler
from pathlib import Path
from datetime import datetime as dt
import logging, asyncio, shutil
from pipeline.runner import run_pipeline
from pipeline.concept_validator import validate_chemistry_concept
from pipeline.cache import concept_cache


logging.basicConfig(level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
logger = logging.getLogger(__name__)
_start = dt.utcnow()

app = FastAPI(title="Chemistry Video Request Service", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, generic_exception_handler)

@app.on_event("startup")
async def startup():
    errors = []
    if not shutil.which("ffmpeg"): errors.append("FFmpeg not found")
    if not settings.anthropic_api_key: errors.append("ANTHROPIC_API_KEY not set")
    if not settings.gemini_api_key:
        logger.warning("GEMINI_API_KEY not set — fallback disabled")
    try:
        t = settings.artifacts_dir / ".wt"; t.touch(); t.unlink()
    except: errors.append("artifacts/ not writable")
    if errors: raise RuntimeError(f"Startup failed: {errors}")
    logger.info("✅ All startup checks passed")

async def mock_pipeline(job_id: str):
    await asyncio.sleep(2)
    job = store.get(job_id)
    if job:
        job.update_status(JobStatus.COMPLETED, "Mock done")
        store.update(job)

def _resp(job) -> VideoJobResponse:
    dl = f"/videos/{job.id}/download" if job.status==JobStatus.COMPLETED else None
    return VideoJobResponse(id=job.id, concept=job.concept,
        language=job.language, level=job.level, status=job.status,
        created_at=job.created_at, updated_at=job.updated_at,
        completed_at=job.completed_at, progress_note=job.progress_note,
        error=job.error, download_url=dl)
"""
@app.post("/videos", response_model=VideoJobResponse, status_code=202)
async def create_video(body: VideoJobCreate, bg: BackgroundTasks):
    job = store.create(body.concept, body.language, body.level)
    bg.add_task(mock_pipeline, job.id)
    return _resp(job)
"""
@app.post("/videos", response_model=VideoJobResponse, status_code=202)
async def create_video(body: VideoJobCreate, bg: BackgroundTasks):
    v = await validate_chemistry_concept(body.concept)
    if not v["is_valid"]:
        raise HTTPException(422, {"message":"Not a valid chemistry concept",
                                  "reason": v["reason"]})
    concept = v["normalized_concept"] or body.concept

    # Cache check
    cached = concept_cache.get(concept)
    if cached:
        job = store.create(concept, body.language, body.level)
        job.artifact_path = cached
        job.update_status(JobStatus.COMPLETED, "Served from cache")
        store.update(job)
        store._metrics["cache_hits"] += 1
        return _resp(job)

    job = store.create(concept, body.language, body.level)
    bg.add_task(run_pipeline, job)
    return _resp(job)

@app.get("/videos", response_model=list[VideoJobResponse])
async def list_videos():
    return [_resp(j) for j in store.list_all()]

@app.get("/videos/{job_id}", response_model=VideoJobResponse)
async def get_video(job_id: str):
    job = store.get(job_id)
    if not job: raise HTTPException(404, "Job not found")
    return _resp(job)

@app.get("/videos/{job_id}/download")
async def download_video(job_id: str):
    job = store.get(job_id)
    if not job: raise HTTPException(404, "Job not found")
    if job.status == JobStatus.FAILED:
        raise HTTPException(500, f"Job failed: {job.error}")
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(409, f"Not ready: {job.status}")
    path = Path(job.artifact_path)
    if not path.exists(): raise HTTPException(404, "Artifact missing")
    return FileResponse(path, media_type="video/mp4")

@app.get("/health")
async def health():
    m = store.metrics()
    c = concept_cache.stats()
    total = m["total_completed"] + m["cache_hits"]
    return {"status":"ok",
            "uptime_seconds": int((dt.utcnow()-_start).total_seconds()),
            "jobs": m,
            "cache": {**c, "hits": m["cache_hits"],
                      "hit_rate_pct": round(m["cache_hits"]/total*100,1) if total else 0},
            "config": {"claude": bool(settings.anthropic_api_key),
                       "gemini": bool(settings.gemini_api_key),
                       "ffmpeg": bool(shutil.which("ffmpeg"))}}
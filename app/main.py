# app/main.py — thêm /script, /regenerate endpoints + webhook
from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from app.models import (VideoJobCreate, VideoJobResponse,
                        ScriptResponse, JobStatus, CostInfo)
from app.store import store
from app.config import settings
from app.exceptions import validation_exception_handler, generic_exception_handler
from pipeline.runner import run_pipeline
from pipeline.concept_validator import validate_chemistry_concept
from pipeline.cache import concept_cache
from pathlib import Path
from datetime import datetime as dt
import logging, shutil, httpx, asyncio

logging.basicConfig(level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s")
logger = logging.getLogger(__name__)
_start = dt.utcnow()

app = FastAPI(
    title="Chemistry Video Request Service",
    description="Submit any chemistry concept → get an educational MP4 video.",
    version="1.0.0",
)
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(Exception, generic_exception_handler)


@app.on_event("startup")
async def startup():
    errors = []
    if not shutil.which("ffmpeg"):
        errors.append("FFmpeg not found")
    if not settings.anthropic_api_key:
        errors.append("ANTHROPIC_API_KEY not set")
    if not settings.gemini_api_key:
        logger.warning("GEMINI_API_KEY not set — Gemini fallback disabled")
    try:
        t = settings.artifacts_dir / ".wt"
        t.touch(); t.unlink()
    except Exception:
        errors.append("artifacts/ not writable")
    if errors:
        raise RuntimeError(f"Startup failed: {errors}")
    logger.info("✅ All startup checks passed")


def _resp(job) -> VideoJobResponse:
    dl = (f"/videos/{job.id}/download"
          if job.status == JobStatus.COMPLETED else None)
    return VideoJobResponse(
        id=job.id, concept=job.concept,
        language=job.language, level=job.level,
        status=job.status,
        created_at=job.created_at, updated_at=job.updated_at,
        completed_at=job.completed_at,
        progress_note=job.progress_note,
        error=job.error, download_url=dl,
        cost=job.cost,
    )


async def _fire_webhook(url: str, job_id: str):
    """POST đến callback_url khi job xong."""
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(url, json={"job_id": job_id, "status": "completed"})
        logger.info(f"Webhook fired: {url}")
    except Exception as e:
        logger.warning(f"Webhook failed {url}: {e}")


async def _pipeline_then_webhook(job):
    """Chạy pipeline, sau đó fire webhook nếu có."""
    await run_pipeline(job)
    if job.callback_url and job.status == JobStatus.COMPLETED:
        await _fire_webhook(job.callback_url, job.id)


# ── POST /videos ──────────────────────────────────────────────────────────
@app.post("/videos", response_model=VideoJobResponse, status_code=202)
async def create_video(body: VideoJobCreate, bg: BackgroundTasks):
    v = await validate_chemistry_concept(body.concept)
    if not v["is_valid"]:
        raise HTTPException(422, {
            "message": "Not a valid chemistry concept",
            "reason": v["reason"],
            "hint": "Ask a chemistry question e.g. 'How does pH work?'"
        })
    concept = v["normalized_concept"] or body.concept

    # Cache hit → return immediately
    cached = concept_cache.get(concept)
    if cached:
        job = store.create(concept, body.language, body.level)
        job.artifact_path = cached
        job.callback_url = body.callback_url
        job.update_status(JobStatus.COMPLETED, "Served from cache")
        store.update(job)
        store._metrics["cache_hits"] += 1
        return _resp(job)

    job = store.create(concept, body.language, body.level)
    job.callback_url = body.callback_url
    store.update(job)
    bg.add_task(_pipeline_then_webhook, job)
    return _resp(job)


# ── GET /videos ───────────────────────────────────────────────────────────
@app.get("/videos", response_model=list[VideoJobResponse])
async def list_videos():
    return [_resp(j) for j in store.list_all()]


# ── GET /videos/{id} ──────────────────────────────────────────────────────
@app.get("/videos/{job_id}", response_model=VideoJobResponse)
async def get_video(job_id: str):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return _resp(job)


# ── GET /videos/{id}/script ───────────────────────────────────────────────
@app.get("/videos/{job_id}/script", response_model=ScriptResponse)
async def get_script(job_id: str):
    """Trả về script JSON đã dùng để tạo video."""
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if not job.script:
        raise HTTPException(404, "Script not available yet — job may still be processing")
    return ScriptResponse(job_id=job_id, concept=job.concept, script=job.script)


# ── GET /videos/{id}/download ─────────────────────────────────────────────
@app.get("/videos/{job_id}/download")
async def download_video(job_id: str):
    job = store.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    if job.status == JobStatus.FAILED:
        raise HTTPException(500, f"Job failed: {job.error}")
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(409, f"Not ready: {job.status}. Poll GET /videos/{job_id}")
    path = Path(job.artifact_path)
    if not path.exists():
        raise HTTPException(404, "Artifact file missing")
    return FileResponse(path, media_type="video/mp4",
                        filename=f"chemistry_{job_id[:8]}.mp4")


# ── POST /videos/{id}/regenerate ──────────────────────────────────────────
@app.post("/videos/{job_id}/regenerate",
          response_model=VideoJobResponse, status_code=202)
async def regenerate_video(job_id: str, bg: BackgroundTasks):
    """Tái tạo video với script mới (LLM non-deterministic → kết quả khác)."""
    old_job = store.get(job_id)
    if not old_job:
        raise HTTPException(404, "Job not found")
    if old_job.status not in (JobStatus.COMPLETED, JobStatus.FAILED):
        raise HTTPException(409, "Job still running — wait for it to complete first")

    # Xóa cache để force regenerate
    concept_cache._store.pop(
        concept_cache._key(old_job.concept), None
    )

    # Tạo job mới với cùng concept
    new_job = store.create(old_job.concept, old_job.language, old_job.level)
    new_job.callback_url = old_job.callback_url
    store.update(new_job)
    bg.add_task(_pipeline_then_webhook, new_job)

    logger.info(f"Regenerating {old_job.concept!r} as job {new_job.id}")
    return _resp(new_job)


# ── GET /health ───────────────────────────────────────────────────────────
@app.get("/health", include_in_schema=True, tags=["ops"])
async def health():
    m = store.metrics()
    c = concept_cache.stats()
    total = m["total_completed"] + m["cache_hits"]
    return {
        "status": "ok",
        "uptime_seconds": int((dt.utcnow() - _start).total_seconds()),
        "jobs": m,
        "cache": {
            **c,
            "hits": m["cache_hits"],
            "hit_rate_pct": round(m["cache_hits"] / total * 100, 1) if total else 0,
        },
        "config": {
            "claude": bool(settings.anthropic_api_key),
            "gemini": bool(settings.gemini_api_key),
            "ffmpeg": bool(shutil.which("ffmpeg")),
        },
    }
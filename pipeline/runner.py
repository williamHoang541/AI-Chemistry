import asyncio, logging, shutil
from pathlib import Path
from app.models import VideoJob, JobStatus
from app.store import store
from app.config import settings
from pipeline.script_gen import generate_script
from pipeline.visual_gen import generate_all_visuals
from pipeline.frame_composer import compose_frame
from pipeline.audio_gen import generate_all_audio
from pipeline.video_render import render_full_video
from pipeline.cache import concept_cache

logger = logging.getLogger(__name__)

async def run_pipeline(job: VideoJob):
    temp = settings.temp_dir / job.id
    temp.mkdir(parents=True, exist_ok=True)
    try:
        _up(job, JobStatus.SCRIPT_GEN, "Generating script...")
        script = await asyncio.wait_for(
            generate_script(job.concept, level=job.level),
            timeout=settings.script_timeout)

        _up(job, JobStatus.VISUAL_GEN, "Creating diagrams...")
        raw_pngs = await asyncio.wait_for(
            generate_all_visuals(script["slides"], temp),
            timeout=settings.visual_timeout)

        composed, total = [], len(raw_pngs)
        for i,(png,slide) in enumerate(zip(raw_pngs, script["slides"]),1):
            out = temp / f"composed_{i:02d}.png"
            await compose_frame(png, i, total, slide.get("narration","")[:80], out)
            composed.append(out)

        _up(job, JobStatus.AUDIO_GEN, f"Generating audio (0/{total})...")
        audios = await asyncio.wait_for(
            generate_all_audio(script["slides"], temp, language=job.language),
            timeout=settings.audio_timeout)

        _up(job, JobStatus.RENDERING, "Rendering video...")
        video = await asyncio.wait_for(
            render_full_video(composed, audios, job.id, settings.artifacts_dir),
            timeout=settings.render_timeout)

        job.artifact_path = str(video)
        _up(job, JobStatus.COMPLETED, f"Done ({video.stat().st_size//1000}KB)")
        concept_cache.set(job.concept, str(video))

    except asyncio.TimeoutError:
        job.error = f"Timeout at {job.status.value}"
        _up(job, JobStatus.FAILED, None); store.update(job)
    except Exception as e:
        job.error = str(e)
        _up(job, JobStatus.FAILED, None); store.update(job)
        logger.error(f"Job {job.id} FAILED: {e}", exc_info=True)
    finally:
        if temp.exists(): shutil.rmtree(temp)

def _up(job, status, note):
    job.update_status(status, note); store.update(job)
    logger.info(f"Job {job.id}: {status.value}" + (f" — {note}" if note else ""))
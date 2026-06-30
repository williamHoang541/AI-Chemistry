# pipeline/runner.py — pass cost_info qua pipeline
import asyncio, logging, shutil
from pathlib import Path
from app.models import VideoJob, JobStatus, CostInfo
from app.store import store
from app.config import settings
from pipeline.script_gen import generate_script
from pipeline.visual_gen import generate_all_visuals, get_manim_mp4
from pipeline.frame_composer import compose_frame
from pipeline.audio_gen import generate_all_audio
from pipeline.video_render import render_full_video, merge_video_audio
from pipeline.cache import concept_cache

logger = logging.getLogger(__name__)


async def run_pipeline(job: VideoJob):
    temp = settings.temp_dir / job.id
    temp.mkdir(parents=True, exist_ok=True)

    # Cost tracker dùng chung cho toàn bộ pipeline
    cost = CostInfo()

    try:
        # ── Step 1: Script ──────────────────────────────────
        _up(job, JobStatus.SCRIPT_GEN, "Generating script...")
        script = await asyncio.wait_for(
            generate_script(job.concept, level=job.level, cost_info=cost),
            timeout=settings.script_timeout
        )
        # Lưu script vào job để GET /videos/{id}/script trả về
        job.script = script
        store.update(job)

        slides = script["slides"]
        total = len(slides)

        # ── Step 2: Visuals ─────────────────────────────────
        _up(job, JobStatus.VISUAL_GEN, "Creating animations...")
        raw_pngs = await asyncio.wait_for(
            generate_all_visuals(slides, temp, cost_info=cost),
            timeout=settings.visual_timeout
        )

        # ── Step 3: Audio ───────────────────────────────────
        _up(job, JobStatus.AUDIO_GEN, f"Generating audio (0/{total})...")
        audio_paths = await asyncio.wait_for(
            generate_all_audio(slides, temp, language=job.language),
            timeout=settings.audio_timeout
        )

        # ── Step 4: Render ──────────────────────────────────
        _up(job, JobStatus.RENDERING, "Rendering final video...")
        final_clips = []

        for i, (slide, png, audio) in enumerate(
            zip(slides, raw_pngs, audio_paths), 1
        ):
            clip_path = temp / f"final_clip_{i:02d}.mp4"
            manim_mp4 = get_manim_mp4(slide["index"], temp)

            if manim_mp4:
                logger.info(f"Slide {i}: Manim MP4 + audio")
                await merge_video_audio(manim_mp4, audio, clip_path)
            else:
                logger.info(f"Slide {i}: PNG frame + audio")
                composed = temp / f"composed_{i:02d}.png"
                await compose_frame(
                    png, i, total,
                    slide.get("narration", "")[:80],
                    composed
                )
                await _render_png_clip(
                    composed, audio, clip_path,
                    slide.get("narration", ""),
                    is_quiz=slide.get("is_quiz", False)
                )

            final_clips.append(clip_path)
            _up(job, JobStatus.RENDERING, f"Rendered {i}/{total} slides...")

        # ── Step 5: Concat ──────────────────────────────────
        video = await asyncio.wait_for(
            _concat_clips(final_clips,
                          settings.artifacts_dir / f"{job.id}.mp4"),
            timeout=settings.render_timeout
        )

        # Lưu cost vào job
        job.cost = cost
        job.artifact_path = str(video)
        cost_str = f"${cost.cost_usd:.4f}"
        _up(job, JobStatus.COMPLETED,
            f"Done ({video.stat().st_size // 1000}KB, cost {cost_str})")
        logger.info(
            f"Job {job.id} COMPLETED — "
            f"cost={cost_str}, tokens={cost.total_input_tokens}in/{cost.total_output_tokens}out, "
            f"claude={cost.claude_calls} gemini={cost.gemini_calls}"
        )
        concept_cache.set(job.concept, str(video))

    except asyncio.TimeoutError:
        job.error = f"Timeout at step: {job.status.value}"
        job.cost = cost
        _up(job, JobStatus.FAILED, None)
        store.update(job)

    except Exception as e:
        job.error = str(e)
        job.cost = cost
        _up(job, JobStatus.FAILED, None)
        store.update(job)
        logger.error(f"Job {job.id} FAILED: {e}", exc_info=True)

    finally:
        if temp.exists():
            shutil.rmtree(temp)


async def _render_png_clip(
    png_path: Path,
    audio_path: Path,
    clip_path: Path,
    narration: str = "",
    is_quiz: bool = False
):
    """FFmpeg: PNG + audio → MP4. Quiz slides có style khác."""
    from pipeline.audio_gen import get_audio_duration
    from pipeline.constants import (VIDEO_CODEC, VIDEO_PRESET, VIDEO_CRF,
                                    AUDIO_CODEC, AUDIO_BITRATE,
                                    VIDEO_WIDTH, VIDEO_HEIGHT)
    import subprocess

    duration = await get_audio_duration(audio_path) + 0.4
    safe = (narration.replace("\\", "\\\\")
                 .replace("'", "\u2019")
                 .replace(":", "\\:")
                 .replace("%", "\\%")
                 .replace("[", "\\[")
                 .replace("]", "\\]")
                 .replace(",", "\\,"))[:80]

    # Quiz slides: nền tím, text lớn hơn
    if is_quiz:
        vf = (f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT},"
              f"format=yuv420p,"
              f"fade=t=in:st=0:d=0.3")
        if safe:
            vf += (f",drawtext=text='{safe}'"
                   f":fontsize=20:fontcolor=white"
                   f":box=1:boxcolor=purple@0.7:boxborderw=8"
                   f":x=(w-text_w)/2:y=h-th-30")
    else:
        vf = (f"scale={VIDEO_WIDTH}:{VIDEO_HEIGHT},"
              f"format=yuv420p,"
              f"fade=t=in:st=0:d=0.3")
        if safe:
            vf += (f",drawtext=text='{safe}'"
                   f":fontsize=22:fontcolor=white"
                   f":box=1:boxcolor=black@0.6:boxborderw=6"
                   f":x=(w-text_w)/2:y=h-th-30")

    cmd = [
        "ffmpeg", "-y",
        "-loop", "1", "-i", str(png_path),
        "-i", str(audio_path),
        "-c:v", VIDEO_CODEC, "-preset", VIDEO_PRESET, "-crf", VIDEO_CRF,
        "-vf", vf,
        "-c:a", AUDIO_CODEC, "-b:a", AUDIO_BITRATE,
        "-t", str(duration),
        "-shortest", "-movflags", "+faststart",
        str(clip_path)
    ]
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, lambda: subprocess.run(
        cmd, capture_output=True, text=True, timeout=120
    ))
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg clip failed:\n{result.stderr[-400:]}")


async def _concat_clips(clips: list[Path], output: Path) -> Path:
    import subprocess
    from pipeline.validator import validate_video_file

    if len(clips) == 1:
        shutil.copy(clips[0], output)
        return output

    concat_file = output.parent / f"concat_{output.stem}.txt"
    with open(concat_file, "w") as f:
        for c in clips:
            f.write(f"file '{c.resolve()}'\n")

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_file),
        "-c", "copy",
        "-movflags", "+faststart",
        str(output)
    ]
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, lambda: subprocess.run(
        cmd, capture_output=True, text=True, timeout=120
    ))
    concat_file.unlink(missing_ok=True)

    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg concat failed:\n{result.stderr[-400:]}")

    errors = validate_video_file(output)
    if errors:
        raise RuntimeError(f"Video validation: {errors}")
    return output


def _up(job: VideoJob, status: JobStatus, note: str | None):
    job.update_status(status, note)
    store.update(job)
    logger.info(f"Job {job.id}: {status.value}"
                + (f" — {note}" if note else ""))
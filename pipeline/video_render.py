import asyncio, logging, subprocess,sys
from pathlib import Path
from pipeline.audio_gen import get_audio_duration
from pipeline.validator import validate_video_file
from pipeline.constants import VIDEO_CODEC,VIDEO_PRESET,VIDEO_CRF,AUDIO_CODEC,AUDIO_BITRATE,VIDEO_WIDTH,VIDEO_HEIGHT

logger = logging.getLogger(__name__)
RESOLUTION = f"{VIDEO_WIDTH}:{VIDEO_HEIGHT}"
_FFMPEG = "ffmpeg"
if (Path(__file__).parent.parent / "ffmpeg.exe").exists():
    _FFMPEG = str(Path(__file__).parent.parent / "ffmpeg.exe")
async def render_slide_clip(png_path, audio_path, slide_index,
                             job_temp_dir, narration_text="", pause_after=0.4) -> Path:
    clip_path = job_temp_dir / f"clip_{slide_index:02d}.mp4"
    duration = await get_audio_duration(audio_path)
    total = duration + pause_after
    safe_text = (narration_text.replace("'","\\'").replace(":","\\:").replace("%","\\%"))[:80]
    vf = f"scale={RESOLUTION},format=yuv420p,fade=t=in:st=0:d=0.3"
    if safe_text:
        vf += (f",drawtext=text='{safe_text}':fontsize=22:fontcolor=white"
               f":box=1:boxcolor=black@0.6:boxborderw=6"
               f":x=(w-text_w)/2:y=h-th-30")
    cmd = [_FFMPEG,"-y","-loop","1","-i",str(png_path),"-i",str(audio_path),
           "-c:v",VIDEO_CODEC,"-preset",VIDEO_PRESET,"-crf",VIDEO_CRF,
           "-vf",vf,"-c:a",AUDIO_CODEC,"-b:a",AUDIO_BITRATE,
           "-t",str(total),"-shortest","-movflags","+faststart",str(clip_path)]
    await _run(cmd, f"slide {slide_index}")
    return clip_path

async def concat_clips(clip_paths, output_path) -> Path:
    if len(clip_paths) == 1:
        import shutil; shutil.copy(clip_paths[0], output_path); return output_path
    cf = output_path.parent / "concat_list.txt"
    with open(cf,"w") as f:
        for c in clip_paths: f.write(f"file '{c.resolve()}'\n")
    cmd = [_FFMPEG,"-y","-f","concat","-safe","0","-i",str(cf),
           "-c","copy","-movflags","+faststart",str(output_path)]
    await _run(cmd, "concat")
    errors = validate_video_file(output_path)
    if errors: raise RuntimeError(f"Video invalid: {errors}")
    return output_path

async def render_full_video(composed_pngs, audio_paths, job_id, artifacts_dir) -> Path:
    output_path = artifacts_dir / f"{job_id}.mp4"
    temp_dir = composed_pngs[0].parent
    clips = []
    for i,(png,audio) in enumerate(zip(composed_pngs,audio_paths),1):
        clips.append(await render_slide_clip(png, audio, i, temp_dir))
    return await concat_clips(clips, output_path)

async def _run(cmd, step):
    loop = asyncio.get_event_loop()
    proc = await loop.run_in_executor(None, lambda: subprocess.run(
        cmd, capture_output=True, text=True, timeout=120))
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg [{step}] failed:\n{proc.stderr[-500:]}")
    
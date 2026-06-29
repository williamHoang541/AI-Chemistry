import edge_tts, asyncio, logging
from pathlib import Path
from pipeline.retry import with_retry
from pipeline.validator import validate_audio_file

logger = logging.getLogger(__name__)

VOICE_MAP = {
    "en": ("en-US-GuyNeural",     "en-US-JennyNeural"),
    "vi": ("vi-VN-NamMinhNeural", "vi-VN-HoaiMyNeural"),
    "es": ("es-ES-AlvaroNeural",  "es-ES-ElviraNeural"),
    "fr": ("fr-FR-HenriNeural",   "fr-FR-DeniseNeural"),
    "de": ("de-DE-ConradNeural",  "de-DE-KatjaNeural"),
}

@with_retry(max_attempts=3, base_delay=2.0)
async def generate_slide_audio(narration, slide_index, job_temp_dir,
                                language="en") -> Path:
    output_path = job_temp_dir / f"audio_{slide_index:02d}.mp3"
    primary, fallback = VOICE_MAP.get(language, VOICE_MAP["en"])
    for voice in [primary, fallback]:
        try:
            await edge_tts.Communicate(text=narration, voice=voice).save(str(output_path))
            if not validate_audio_file(output_path): return output_path
        except Exception as e:
            logger.warning(f"Voice {voice} failed: {e}")
            if output_path.exists(): output_path.unlink()
    from gtts import gTTS
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, lambda: gTTS(narration, lang="en").save(str(output_path)))
    return output_path

async def generate_all_audio(slides, job_temp_dir, language="en") -> list[Path]:
    paths = []
    for slide in slides:
        path = await generate_slide_audio(slide["narration"], slide["index"],
                                           job_temp_dir, language=language)
        paths.append(path)
        await asyncio.sleep(0.5)
    return paths

async def get_audio_duration(mp3_path: Path) -> float:
    try:
        from mutagen.mp3 import MP3
        return MP3(str(mp3_path)).info.length
    except: return max(mp3_path.stat().st_size / 150, 3.0)
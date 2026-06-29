from pathlib import Path

def validate_script(script: dict) -> list[str]:
    errors = []
    if not script.get("title"): errors.append("Missing title")
    slides = script.get("slides", [])
    if len(slides) < 3: errors.append(f"Too few slides: {len(slides)}")
    if len(slides) > 8: errors.append(f"Too many slides: {len(slides)}")
    total = sum(s.get("duration_hint",0) for s in slides)
    if not (60 <= total <= 180): errors.append(f"Duration {total}s out of range")
    for i, s in enumerate(slides):
        if len(s.get("narration","").split()) < 5:
            errors.append(f"Slide {i}: narration too short")
        if not s.get("visual_description"):
            errors.append(f"Slide {i}: missing visual_description")
    return errors

def validate_audio_file(path: Path) -> list[str]:
    errors = []
    if not path.exists(): errors.append(f"Not found: {path}"); return errors
    if path.stat().st_size < 1000: errors.append("Audio too small")
    return errors

def validate_video_file(path: Path) -> list[str]:
    errors = []
    if not path.exists(): errors.append(f"Not found: {path}"); return errors
    if path.stat().st_size < 50_000: errors.append("Video too small")
    return errors
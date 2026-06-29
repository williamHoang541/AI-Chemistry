from pydantic_settings import BaseSettings
from pathlib import Path

class Settings(BaseSettings):
    # Bắt buộc
    anthropic_api_key: str
    anthropic_base_url: str = "https://taphoaapi.info.vn"

    # Gemini fallback (optional)
    gemini_api_key: str = ""
    claude_model: str = "claude-opus-4-6"
    gemini_model: str = "gemini-2.0-flash"

    # Dirs
    artifacts_dir: Path = Path("artifacts")
    temp_dir: Path = Path("temp")

    # Timeouts
    script_timeout: int = 45
    visual_timeout: int = 120
    audio_timeout: int = 90
    render_timeout: int = 180

    # Khác
    max_retries: int = 3
    cache_ttl_hours: int = 24
    max_concept_length: int = 300

    model_config = {"env_file": ".env"}

settings = Settings()
settings.artifacts_dir.mkdir(exist_ok=True)
settings.temp_dir.mkdir(exist_ok=True)
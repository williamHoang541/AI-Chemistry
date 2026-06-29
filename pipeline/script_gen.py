from pipeline.llm_client import llm_json
from pipeline.retry import with_retry
from pipeline.validator import validate_script
import logging

logger = logging.getLogger(__name__)

SYSTEM = """You are an expert science educator creating scripts for short
educational videos (90-120 seconds). Return ONLY valid JSON:
{
  "title": "concise video title",
  "slides": [
    {"index":1, "narration":"15-25 words",
     "visual_description":"specific diagram description",
     "visual_type":"scale|diagram|comparison|molecules|graph|reaction",
     "duration_hint":20}
  ]
}
Rules: 4-6 slides, 90-120s total, use chemical symbols."""

LEVEL_INSTRUCTIONS = {
    "simple":      "Use everyday analogies, no technical terms, for age 10-14.",
    "high_school": "High-school level. Use proper terminology with brief definitions.",
    "university":  "University level. Use full technical terminology and equations.",
}

@with_retry(max_attempts=3, base_delay=2.0)
async def generate_script(concept: str, level: str = "high_school") -> dict:
    level_instr = LEVEL_INSTRUCTIONS.get(level, LEVEL_INSTRUCTIONS["high_school"])
    script = await llm_json(
        system=SYSTEM,
        user=f"Create script for: {concept}\nLevel: {level_instr}",
        timeout=45)
    errors = validate_script(script)
    if errors: raise ValueError(f"Script invalid: {errors}")
    return script
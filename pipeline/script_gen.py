# pipeline/script_gen.py — thêm quiz slide + cost tracking
from pipeline.llm_client import llm_json
from pipeline.retry import with_retry
from pipeline.validator import validate_script
import logging

logger = logging.getLogger(__name__)

SYSTEM = """You are an expert science educator creating scripts for short
educational videos (90-120 seconds).

Return ONLY valid JSON, no markdown:
{
  "title": "concise video title",
  "slides": [
    {
      "index": 1,
      "narration": "15-25 words, clear and educational",
      "visual_description": "specific chemistry diagram description for animation",
      "visual_type": "scale|diagram|comparison|molecules|graph|reaction",
      "duration_hint": 20,
      "is_quiz": false
    }
  ]
}

Rules:
- 4-5 explanation slides + 1 quiz slide at the end (total 5-6 slides)
- The LAST slide must be a quiz: set is_quiz=true
- Quiz slide narration: "Quick check: [multiple choice question]? A) ... B) ... C) ..."
- Quiz slide visual_description: show the question text and 3 options visually
- Quiz slide visual_type: "comparison"
- Use chemical symbols and formulas where appropriate
- Adapt explanation depth to the level specified"""

LEVEL_INSTRUCTIONS = {
    "simple":      "Use everyday analogies, no technical terms, for age 10-14.",
    "high_school": "High-school level. Use proper terminology with brief definitions.",
    "university":  "University level. Use full technical terminology and equations.",
}


@with_retry(max_attempts=3, base_delay=2.0)
async def generate_script(
    concept: str,
    level: str = "high_school",
    cost_info=None
) -> dict:
    level_instr = LEVEL_INSTRUCTIONS.get(level, LEVEL_INSTRUCTIONS["high_school"])
    script = await llm_json(
        system=SYSTEM,
        user=f"Create script for: {concept}\nLevel: {level_instr}",
        timeout=45,
        cost_info=cost_info
    )
    errors = validate_script(script)
    if errors:
        raise ValueError(f"Script invalid: {errors}")
    logger.info(f"Script OK: {len(script['slides'])} slides for '{concept}'")
    return script
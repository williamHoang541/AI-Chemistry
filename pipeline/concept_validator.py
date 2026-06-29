from pipeline.llm_client import llm_json
import logging

logger = logging.getLogger(__name__)

SYSTEM = """You are a subject classifier for an educational chemistry video platform.
Return ONLY valid JSON:
{"is_valid":true,"reason":"one sentence","normalized_concept":"cleaned question","suggested_title":"short title"}
ACCEPT: chemistry topics (atoms, bonds, reactions, acids/bases, periodic table, thermodynamics, electrochemistry, organic chem, kinetics, equilibrium).
REJECT: not chemistry (biology, physics, math), too vague, inappropriate."""

async def validate_chemistry_concept(concept: str) -> dict:
    if not concept or len(concept.strip()) < 5:
        return {"is_valid":False,"reason":"Too short","normalized_concept":None,"suggested_title":None}
    if len(concept) > 300:
        return {"is_valid":False,"reason":"Too long","normalized_concept":None,"suggested_title":None}
    try:
        result = await llm_json(system=SYSTEM, user=f"Classify: {concept}", timeout=15)
        return {"is_valid": bool(result.get("is_valid",False)),
                "reason": result.get("reason",""),
                "normalized_concept": result.get("normalized_concept") or concept,
                "suggested_title": result.get("suggested_title")}
    except Exception as e:
        logger.warning(f"Validator error: {e} — failing open")
        return {"is_valid":True,"reason":"Validator unavailable","normalized_concept":concept,"suggested_title":None}
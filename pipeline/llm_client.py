import requests
from google import genai
from google.genai import types
import asyncio, json, logging
from app.config import settings

logger = logging.getLogger(__name__)

# Gemini client (fallback)
_gemini = None
if settings.gemini_api_key:
    _gemini = genai.Client(api_key=settings.gemini_api_key)


async def llm_json(system: str, user: str, timeout: int = 30) -> dict:
    """Claude (taphoaapi) primary -> Gemini fallback. Tra ve dict JSON."""

    # 1. Thu Claude qua taphoaapi
    try:
        logger.info("LLM: trying Claude (taphoaapi)...")
        loop = asyncio.get_event_loop()
        text = await asyncio.wait_for(
            loop.run_in_executor(None, _call_claude, system, user),
            timeout=timeout,
        )
        result = _parse_json(text)
        logger.info("LLM: Claude OK")
        return result
    except asyncio.TimeoutError:
        logger.warning("Claude failed: timeout -- trying Gemini...")
    except Exception as e:
        logger.warning(f"Claude failed: {e} -- trying Gemini...")

    # 2. Fallback Gemini
    if not _gemini:
        raise RuntimeError(
            "Claude failed and GEMINI_API_KEY not set. "
            "Add GEMINI_API_KEY to .env (free at aistudio.google.com)"
        )

    try:
        logger.info("LLM: trying Gemini...")
        loop = asyncio.get_event_loop()
        resp = await asyncio.wait_for(
            loop.run_in_executor(None, _call_gemini, system, user),
            timeout=timeout,
        )
        result = _parse_json(resp.text.strip())
        logger.info("LLM: Gemini OK")
        return result
    except asyncio.TimeoutError:
        raise RuntimeError("Both Claude and Gemini failed. Last error: Gemini timeout")
    except Exception as e:
        raise RuntimeError(f"Both Claude and Gemini failed. Last error: {e}")


def _call_claude(system: str, user: str) -> str:
    """
    Goi Claude qua taphoaapi — server luon tra SSE stream.
    Gop tat ca content_block_delta lai thanh full text.
    """
    base_url = getattr(settings, "anthropic_base_url", "https://taphoaapi.info.vn")
    url = f"{base_url}/v1/messages"
    headers = {
        "x-api-key": settings.anthropic_api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }
    body = {
        "model": settings.claude_model,
        "max_tokens": 4000,
        "stream": True,
        "system": system,
        "messages": [{"role": "user", "content": user}],
    }
    resp = requests.post(url, headers=headers, json=body, timeout=60, stream=True)
    resp.raise_for_status()

    # Parse SSE: gom cac content_block_delta co type="text_delta"
    text_chunks = []
    for raw_line in resp.iter_lines():
        if not raw_line:
            continue
        line = raw_line.decode("utf-8") if isinstance(raw_line, bytes) else raw_line
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str in ("", "[DONE]"):
            continue
        try:
            event = json.loads(data_str)
        except json.JSONDecodeError:
            continue
        # Lay text tu content_block_delta
        if event.get("type") == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                text_chunks.append(delta.get("text", ""))

    result = "".join(text_chunks)
    if not result:
        raise ValueError("Claude returned empty text from stream")
    return result


def _call_gemini(system: str, user: str):
    """Goi Gemini Flash voi JSON mode bat san."""
    return _gemini.models.generate_content(
        model=settings.gemini_model,
        contents=f"{system}\n\n---\n{user}",
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        ),
    )


def _parse_json(raw: str) -> dict:
    """Strip markdown fences roi parse JSON."""
    raw = raw.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
    return json.loads(raw.strip())
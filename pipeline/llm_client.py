import requests
from google import genai
from google.genai import types
import asyncio, json, logging
from app.config import settings

logger = logging.getLogger(__name__)

_gemini = None
if settings.gemini_api_key:
    _gemini = genai.Client(api_key=settings.gemini_api_key)


async def llm_json(
    system: str,
    user: str,
    timeout: int = 30,
    cost_info=None,   # CostInfo object từ models.py, optional
) -> dict:
    """Claude (taphoaapi) primary → Gemini fallback. Trả về dict JSON."""

    # ── 1. Thử Claude ──────────────────────────────────────
    try:
        logger.info("LLM: trying Claude (taphoaapi)...")
        loop = asyncio.get_event_loop()
        text, usage = await asyncio.wait_for(
            loop.run_in_executor(None, _call_claude, system, user),
            timeout=timeout,
        )
        result = _parse_json(text)
        # Track cost nếu có cost_info
        if cost_info is not None and usage:
            cost_info.add_call(
                "claude",
                usage.get("input_tokens", 0),
                usage.get("output_tokens", 0),
            )
        logger.info(
            f"LLM: Claude OK — "
            f"in={usage.get('input_tokens', 0)} "
            f"out={usage.get('output_tokens', 0)}"
        )
        return result

    except asyncio.TimeoutError:
        logger.warning("Claude failed: timeout — trying Gemini...")
    except Exception as e:
        logger.warning(f"Claude failed: {e} — trying Gemini...")

    # ── 2. Fallback Gemini ──────────────────────────────────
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
        # Track Gemini cost nếu có cost_info
        if cost_info is not None and hasattr(resp, "usage_metadata"):
            meta = resp.usage_metadata
            cost_info.add_call(
                "gemini",
                getattr(meta, "prompt_token_count", 0),
                getattr(meta, "candidates_token_count", 0),
            )
        logger.info("LLM: Gemini OK")
        return result

    except asyncio.TimeoutError:
        raise RuntimeError("Both Claude and Gemini failed. Last error: Gemini timeout")
    except Exception as e:
        raise RuntimeError(f"Both Claude and Gemini failed. Last error: {e}")


def _call_claude(system: str, user: str) -> tuple[str, dict]:
    """
    Gọi Claude qua taphoaapi — server luôn trả SSE stream.
    Gom tất cả content_block_delta thành full text.
    Trả về (text, usage_dict).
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

    resp = requests.post(url, headers=headers, json=body,
                         stream=True, timeout=60)
    resp.raise_for_status()

    # Parse SSE: gom cac content_block_delta co type="text_delta"
    text_chunks = []
    usage = {}

    for raw_line in resp.iter_lines():
        if not raw_line:
            continue
        line = (raw_line.decode("utf-8")
                if isinstance(raw_line, bytes) else raw_line)
        if not line.startswith("data:"):
            continue
        data_str = line[5:].strip()
        if data_str in ("", "[DONE]"):
            continue

        try:
            event = json.loads(data_str)
        except json.JSONDecodeError:
            continue

        etype = event.get("type", "")

        # Lấy text từ content_block_delta
        if etype == "content_block_delta":
            delta = event.get("delta", {})
            if delta.get("type") == "text_delta":
                text_chunks.append(delta.get("text", ""))

        # Lấy usage từ message_start (input tokens)
        elif etype == "message_start":
            msg = event.get("message", {})
            if "usage" in msg:
                usage.update(msg["usage"])

        # Lấy usage từ message_delta (output tokens)
        elif etype == "message_delta":
            if "usage" in event:
                usage.update(event["usage"])

    result = "".join(text_chunks)
    if not result:
        raise ValueError("Claude returned empty text from stream")

    return result, usage


def _call_gemini(system: str, user: str):
    """Gọi Gemini Flash với JSON mode bật sẵn."""
    return _gemini.models.generate_content(
        model=settings.gemini_model,
        contents=f"{system}\n\n---\n{user}",
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        ),
    )


def _parse_json(raw: str) -> dict:
    """Strip markdown fences rồi parse JSON."""
    raw = raw.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        raw = "\n".join(
            lines[1:-1] if lines[-1].strip() == "```" else lines[1:]
        )
    return json.loads(raw.strip())
# Architecture

## Job Lifecycle

```
POST /videos
     │
     ▼
validate\_chemistry\_concept()   ← Claude: is this actually chemistry?
     │
     ├─ cache hit? ──► return completed job immediately
     │
     ▼
JobStore.create()              ← status: pending
     │
     ▼  (BackgroundTask)
run\_pipeline(job)
     │
     ├─1─ generate\_script()    ← status: script\_gen
     │       LLM → JSON {title, slides\[]}
     │
     ├─2─ generate\_all\_visuals()  ← status: visual\_gen
     │       per slide: Matplotlib (scale/comparison/diagram)
     │       fallback: CairoSVG from LLM-generated SVG
     │
     ├─3─ generate\_all\_audio()    ← status: audio\_gen
     │       Edge-TTS (neural voice) → MP3
     │       fallback: gTTS
     │
     ├─4─ render\_full\_video()     ← status: rendering
     │       FFmpeg: PNG+MP3 → clip.mp4 per slide
     │       FFmpeg concat → final {job\_id}.mp4
     │
     └─5─ concept\_cache.set()     ← status: completed
              artifacts/{job\_id}.mp4
```

## Persistence Boundary

|Layer|Storage|Survives restart?|
|-|-|-|
|Job metadata|In-memory `JobStore` (dict)|❌ No|
|Video files|`artifacts/\*.mp4` on disk|✅ Yes|
|Concept cache|In-memory `ConceptCache` (dict)|❌ No|
|Temp files|`temp/{job\_id}/` — deleted after render|N/A|

> Jobs are ephemeral by design. To persist across restarts, swap `JobStore` for a SQLite/Redis backend — the interface is already abstracted.

## AI Boundary

|Step|Primary|Fallback|When fallback triggers|
|-|-|-|-|
|Concept validation|Claude (Haiku)|—|—|
|Script generation|Claude (Haiku)|Gemini Flash Lite|Claude error / timeout|
|Visual (scale/comparison)|Matplotlib only|—|—|
|Visual (diagram/other)|Matplotlib only|Claude → SVG|Matplotlib fails|
|Audio|Edge-TTS neural|gTTS|Edge-TTS network error|

## Retry Policy

All LLM calls use `@with\_retry(max\_attempts=3, base\_delay=2.0)` with exponential backoff. Timeouts are configurable via `.env`:

```
SCRIPT\_TIMEOUT=120
VISUAL\_TIMEOUT=180
AUDIO\_TIMEOUT=120
RENDER\_TIMEOUT=180
```

## Cost Analysis

|Component|Model|Cost/video (approx)|
|-|-|-|
|Script gen|claude-haiku-4-5|\~$0.02|
|Concept validation|claude-haiku-4-5|\~$0.005|
|Visual LLM calls|claude-haiku-4-5|\~$0.01 (only on fallback)|
|Audio|Edge-TTS|$0.00 (free)|
|**Total**||**\~$0.03–0.04**|

Cache hit = $0.00.

## Plug-in Path

To add a new visual type (e.g. `"reaction"`):

1. Add handler in `pipeline/visual\_gen.py` → `\_generic\_reaction()`
2. Add case in `generate\_slide\_visual()` before the LLM fallback
3. Add `"reaction"` to the allowed types in `VISUAL\_SYSTEM` prompt

To swap LLM provider: implement `\_call\_newprovider()` in `pipeline/llm\_client.py` and update `llm\_json()` chain.


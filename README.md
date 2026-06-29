# AI Chemistry Video Service

A REST API that generates short educational chemistry videos (60–120s) from a text concept query. Given a question like *"How does the pH scale work?"*, the service uses Claude (via OpenRouter) to write a slide script, renders diagrams with Matplotlib/CairoSVG, synthesizes narration with Edge-TTS, and stitches everything into an MP4 with FFmpeg.

---

## Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.11+ |
| FFmpeg | any recent build (bundled as `ffmpeg.exe`) |
| GTK3 Runtime (Windows) | for CairoSVG — [download here](https://github.com/tschoonj/GTK-for-Windows-Runtime-Environment-Installer/releases) |

API keys required:
- **OpenRouter** — [openrouter.ai](https://openrouter.ai) → Keys → Create Key
- **Google Gemini** (fallback) — [aistudio.google.com](https://aistudio.google.com) → Get API Key

---

## Install

```bash
git clone https://github.com/YOUR_NAME/chemistry-video-service
cd chemistry-video-service

python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS/Linux

pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in your keys:

```env
ANTHROPIC_API_KEY=sk-or-...
ANTHROPIC_BASE_URL=https://openrouter.ai/api
GEMINI_API_KEY=AIzaSy...
CLAUDE_MODEL=claude-haiku-4-5-20251001
GEMINI_MODEL=gemini-2.0-flash-lite
```

---

## Run

```bash
uvicorn app.main:app --reload --port 8000
```

---

## API

### POST /videos — Create a job

```bash
curl -s -X POST http://localhost:8000/videos \
  -H "Content-Type: application/json" \
  -d '{"concept":"How does the pH scale work?"}' | python -m json.tool
```

Optional fields: `language` (default `"en"`), `level` (`"simple"` | `"high_school"` | `"university"`).

Response `202`:
```json
{
  "id": "abc123",
  "status": "pending",
  "concept": "How does the pH scale work?"
}
```

### GET /videos/{id} — Poll status

```bash
curl -s http://localhost:8000/videos/abc123 | python -m json.tool
```

Status transitions: `pending → script_gen → visual_gen → audio_gen → rendering → completed`

### GET /videos/{id}/download — Download MP4

```bash
curl -o output.mp4 http://localhost:8000/videos/abc123/download
```

Returns `409` if not yet completed.

### GET /health

```bash
curl -s http://localhost:8000/health | python -m json.tool
```

### GET /videos — List all jobs

```bash
curl -s http://localhost:8000/videos | python -m json.tool
```

---

## Supported Concepts

Any chemistry topic works. Tested examples:

| Query | Output |
|-------|--------|
| How does the pH scale work? | `sample_outputs/ph_scale.mp4` |
| Why do atoms form covalent bonds? | `sample_outputs/covalent_bonds.mp4` |
| What is the difference between ionic and covalent bonding? | `sample_outputs/ionic_vs_covalent.mp4` |

---

## Test

```bash
# Unit tests (15 tests, no API calls)
pytest tests/ -v

# Full pipeline — generates 3 real videos
python scripts/test_full_pipeline.py

# Stability test — 9 runs across 3 concepts × 3 rounds
python scripts/stability_test.py
```

Expected results: `pytest 15/15`, `test_full_pipeline 3/3`, `stability 9/9`.

---

## Cost

~$0.04 per video using `claude-haiku-4-5` via OpenRouter. Repeated concepts are served from in-memory cache (TTL: 24h) at zero cost.

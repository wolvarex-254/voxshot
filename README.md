# VoxShot 🎙️

**Voice cloning, text-to-speech and transcription in one tool — by [WOLVAREX](https://wolvarex.com).**

🌐 Live: **https://voxshot.xwolf.space**

VoxShot takes a short voice sample (5–30 seconds), clones that voice, and
speaks any text you type in it. The same site also transcribes audio and
video back into text with timestamps. The UI deliberately reuses the exact
shell of its sibling project [SnapShot](https://snapshot.xwolf.space)
(dark, green, mono labels, Playground card) — Screenshot | Video became
**Clone Voice | Transcribe**.

## Features

### Clone Voice
- Upload, drag-and-drop, or record a reference voice in the browser (5–30s, one speaker, quiet room works best)
- Type up to 500 characters and generate speech in the cloned voice
- Custom waveform audio player (play/pause, click-to-seek, time, mute) — no native browser player
- Download generated speech as WAV or MP3
- Consent checkbox: only clone your own voice, or a voice you have permission to use

### Transcribe
- Upload or record audio/video (MP3, WAV, M4A, OGG, WebM, MP4), up to 25MB / 3 minutes
- Language auto-detect, English, or Swahili
- Segment timestamps, copy transcript, download `.txt` and `.srt` subtitles

### Privacy & limits (by design)
- Jobs are **private per browser** — tied to a random session token; only its SHA-256 hash is stored server-side, and another session cannot see, download, or delete your jobs
- Reference/source audio is deleted as soon as a job finishes; jobs and outputs **auto-delete after 24 hours**
- One job runs at a time (single CPU queue); per-IP rate limits (10/hour, burst 3/minute)
- Uploads are validated with ffprobe and normalised with ffmpeg — extension alone is never trusted

## How it works

| Layer | Tech |
|---|---|
| Frontend | React + Vite + Tailwind, SnapShot UI shell |
| Backend | Python FastAPI + uvicorn, single FIFO job queue |
| Voice cloning | [Chatterbox Nano](https://github.com/resemble-ai/chatterbox) (110M, English, zero-shot from ~5–10s, MIT) on CPU |
| Transcription | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) `base`, int8, CPU |
| Serving | nginx (static frontend + `/api/` proxy), pm2 |

Models load on demand and only one is resident at a time — switching between
speech and transcription unloads the previous model, and the resident model
unloads after 15 idle minutes. That keeps a small CPU VPS alive.

Honest performance on a 6-core CPU VPS with no GPU (see
[`docs/BENCHMARK.md`](docs/BENCHMARK.md)): roughly 30–42 seconds to generate
~11 seconds of cloned speech, so a full 500-character job takes about
2–3 minutes in queue. Transcription is much faster than real time for short
clips. Swahili **transcription** works; Swahili **speech** (Chatterbox
Multilingual) is implemented behind a flag but off by default — it benchmarked
far too heavy for public CPU use.

## API

All job endpoints require an `X-VoxShot-Session` header (any random
16–128 character token; the frontend generates one per browser).

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/speech` | Clone voice → speech job (multipart: `reference`, `text`, `language`, `consent=true`) |
| `POST` | `/api/transcribe` | Audio → transcript job (multipart: `file`, `language`, `timestamps`) |
| `GET` | `/api/jobs` | List your jobs |
| `GET` | `/api/jobs/:id` | Get one job (poll for status) |
| `GET` | `/api/jobs/:id/file` | Download generated audio (`?format=mp3` for MP3) |
| `DELETE` | `/api/jobs/:id` | Delete a job |
| `GET` | `/api/health` | Service health |

```bash
curl -X POST "https://voxshot.xwolf.space/api/speech" \
  -H "X-VoxShot-Session: YOUR_SESSION" \
  -F "reference=@voice.wav" \
  -F "text=Hello from VoxShot" \
  -F "language=en" -F "consent=true"
```

Full contract: [`backend/README.md`](backend/README.md) and the live
[API docs](https://voxshot.xwolf.space/docs).

## Local development

```bash
# Backend with fake engines (no model downloads — UI/API dev and tests)
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements-test.txt
VOXSHOT_FAKE_ENGINES=1 .venv/bin/uvicorn app.main:app --port 5012

# Frontend (proxies /api to 127.0.0.1:5012)
cd frontend
npm install
npm run dev
```

Real engines: install `backend/requirements.txt` (CPU PyTorch, Chatterbox,
faster-whisper — note the pinned `av==16.1.0`, newer versions break
faster-whisper), set `VOXSHOT_FAKE_ENGINES=0`, and expect multi-GB model
downloads on first use. Configuration is via environment variables — see
[`backend/.env.example`](backend/.env.example).

Tests (fake engines, no models needed):

```bash
cd backend && .venv/bin/python -m pytest
```

## Deploy notes

Production runs the built frontend as static files behind nginx with `/api/`
proxied to the FastAPI backend on `127.0.0.1:5012` under pm2. Templates live
in [`deploy/`](deploy/) — adjust paths, domain, and certificates for your own
host. Regenerate the Open Graph image with `scripts/generate-og.py`
(the PNG itself is not committed).

## Consent & ethics

Voice cloning is powerful and easy to abuse. VoxShot requires an explicit
consent confirmation for every clone job, keeps jobs private, and deletes
everything within 24 hours. Only clone your own voice or a voice you have
clear permission to use, and never use generated speech to impersonate or
deceive anyone.

## Licences

- Chatterbox (Resemble AI) — MIT, including model weights
- faster-whisper (SYSTRAN) — MIT; Whisper model weights by OpenAI — MIT
- This repository's own code — see the repository licence / ask WOLVAREX before reuse

---

Built by **Silent Wolf** · Provider: **WOLVAREX** · Sibling project:
[SnapShot](https://snapshot.xwolf.space)

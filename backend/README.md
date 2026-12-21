# VoxShot backend

Voice cloning + transcription API for VoxShot (`voxshot.xwolf.space`).
FastAPI/uvicorn, Python 3.12, CPU-only, target port **5012** behind nginx
(`/api/` proxied, same shape as SnapShot). Staging build — not deployed
until DNS points at the VPS and Briton confirms.

- **Speech (clone):** Chatterbox Nano (110M, English) via
  `ChatterboxTurboTTS.from_pretrained(device="cpu", nano=True)`.
  Swahili speech via `ChatterboxMultilingualTTS` (`t3_model="v3"`) exists
  behind `VOXSHOT_ENABLE_MULTILINGUAL=1` (default **off** — heavier on CPU,
  benchmark first). With it off, `language=sw` speech returns a clear 400;
  Swahili **transcription** always works.
- **Transcribe:** faster-whisper `base`, int8, CPU.
- **Queue:** single worker thread + process-wide inference lock, FIFO.
  Models load on demand; switching between speech/transcribe unloads the
  previous model so Chatterbox and Whisper are not resident together, and
  the resident model unloads after an idle timeout (default 15 min).
- **Privacy:** jobs are scoped to a per-browser session token
  (`X-VoxShot-Session`); only its SHA-256 hash is stored. Reference/source
  audio is deleted as soon as a job finishes or fails; jobs and outputs
  auto-delete after 24h (configurable).

## API contract

All errors are `{"error": "..."}` with a proper HTTP status.
Job creation and all job endpoints require header
`X-VoxShot-Session: <16-128 chars, [A-Za-z0-9_-]>` (frontend generates and
persists one per browser, e.g. `crypto.randomUUID()` without dashes or any
random token in that charset). Missing → 401, malformed → 400.
Another session's job → 404 (indistinguishable from missing).

### `POST /api/speech` → 202 job JSON
Multipart form:
| field | required | notes |
|---|---|---|
| `reference` | yes | reference voice file, 5–30s, ≤10MB, any audio/video container (validated by ffprobe, normalised to 24kHz mono WAV). `file` accepted as alias. |
| `text` | yes | 1–500 chars |
| `language` | no | `en` (default) or `sw` (400 unless multilingual enabled) |
| `consent` | yes | must be `true` — "I have permission to clone this voice" |

### `POST /api/transcribe` → 202 job JSON
Multipart form:
| field | required | notes |
|---|---|---|
| `file` | yes | audio/video, ≤25MB, ≤3min (ffprobe-validated, normalised to 16kHz mono WAV). `audio` accepted as alias. |
| `language` | no | `auto` (default), `en`, `sw` |
| `timestamps` | no | bool, default `false`; when true, `segments` is populated |

### Jobs
- `GET /api/jobs?limit=50` → `{"jobs": [...], "count": n}` (own session, newest first, limit max 100)
- `GET /api/jobs/{id}` → job JSON (poll `status`)
- `GET /api/jobs/{id}/file` → generated WAV (`?format=mp3` for MP3 copy); speech jobs only
- `DELETE /api/jobs/{id}` → `{"deleted": true, "id": ...}`; 409 while running
- `GET /api/health` → `{status, service, version, fakeEngines, multilingualEnabled, loadedModel, activeJobs}` (no session needed)

Job JSON (camelCase):
```json
{
  "id": "uuid",
  "type": "speech | transcribe",
  "status": "queued | running | completed | failed",
  "createdAt": "2026-12-21T12:50:26Z",
  "updatedAt": "2026-12-21T12:50:26Z",
  "language": "en",
  "durationSeconds": 6.0,
  "textPreview": "first 120 chars or null",
  "transcript": "full transcript or null",
  "segments": [{"start": 0.0, "end": 2.0, "text": "..."}],
  "fileUrl": "/api/jobs/{id}/file or null",
  "downloadName": "voxshot-abcd1234.wav or null",
  "error": "failure message or null"
}
```
Notes: `durationSeconds` is the generated-audio length for speech (null
until completed) and the source length for transcribe (known at creation).
For `language=auto` transcription, `language` updates to the detected
language on completion. `fileUrl`/`downloadName` are set only for
completed speech jobs; transcripts come back in JSON.

### Caps & rate limits (defaults, all env-configurable)
Reference 5–30s / ≤10MB · text ≤500 chars · transcribe ≤25MB / ≤3min ·
per-IP job creation 10/hour + burst 3/minute (429 with `Retry-After`).
Uploads stream to disk with a hard cap (413), are ffprobe-validated (must
have an audio stream; duration from probe, not extension), and are decoded
by ffmpeg with argv lists (no shell) and timeouts. Server-generated ids
and filenames only — client filenames are never used on disk.

## Run locally (fake engines, no models)

```bash
cd backend
python3 -m venv /tmp/voxshot-venv
/tmp/voxshot-venv/bin/pip install -r requirements-test.txt
VOXSHOT_FAKE_ENGINES=1 /tmp/voxshot-venv/bin/uvicorn app.main:app \
    --host 127.0.0.1 --port 5012 --workers 1
```

Fake engines return a 1s tone WAV and a canned transcript — enough to wire
and test the frontend end to end.

## Tests

```bash
cd backend
/tmp/voxshot-venv/bin/python -m pytest tests/ -q
```

Tests use fake engines (no torch/models) and ffmpeg-generated tone
fixtures; they skip audio-fixture tests if ffmpeg is absent. Coverage:
health, consent rejection, text/duration/size caps, Swahili-disabled 400,
session isolation (list/get/file/delete), speech + transcribe lifecycles,
WAV/MP3 download, reference deletion after generation, delete, rate limit,
invalid-media rejection, path-traversal ids, 24h cleanup sweep.

## Production install (VPS, when Briton says deploy)

Python 3.12 venv, CPU-only. **Install order matters** (see the header of
`requirements.txt` for why):

```bash
python3 -m venv /var/www/voxshot/backend/.venv
.venv/bin/pip install torch==2.6.0+cpu torchaudio==2.6.0+cpu \
    --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install -r requirements.txt
# Chatterbox Nano is in git master, not PyPI 0.1.7. --no-deps avoids its
# gradio dependency and keeps the CPU torch build:
.venv/bin/pip install --no-deps \
  "chatterbox-tts @ git+https://github.com/resemble-ai/chatterbox.git@ab55923c27757c90cfcc407baa57dc25a7d25217"
```

System deps: `ffmpeg`/`ffprobe` on PATH. First real job downloads model
weights into `HF_HOME` / `VOXSHOT_MODEL_CACHE_DIR` — point that at a
persistent dir with room (Nano + Whisper base ≈ 1–2GB; multilingual v3
adds more).

Run (pm2, one worker — the queue/rate limiter are in-process by design):

```bash
VOXSHOT_TRUST_PROXY=1 VOXSHOT_DATA_DIR=/var/www/voxshot/backend/data \
HF_HOME=/var/www/voxshot/models \
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 5012 --workers 1
```

nginx: exact `voxshot.xwolf.space` vhost (beats the `*.xwolf.space`
wildcard), static frontend dist + `location /api/ { proxy_pass
http://127.0.0.1:5012; }`, `client_max_body_size 26m;` (transcribe cap is
25MB), generous `proxy_read_timeout` is not needed (jobs are async/poll).
Set `VOXSHOT_TRUST_PROXY=1` only behind that nginx so rate limits key on
`X-Forwarded-For`.

## Layout

```
app/main.py       API routes, single worker, retention cleanup, app factory
app/config.py     env-driven Config (VOXSHOT_*; see .env.example)
app/engines.py    lazy Chatterbox Nano / Multilingual v3 / faster-whisper,
                  fake engines, one-resident-model manager
app/media.py      ffprobe validation + ffmpeg normalisation (no shell)
app/store.py      SQLite job index + per-job files, session hashing
app/ratelimit.py  per-IP burst + hourly limiter
tests/            pytest suite (fake engines)
data/             runtime: voxshot.db + jobs/<id>/ (gitignored)
```

Engine code is importable without heavy deps (`from app.engines import
EngineManager`); `create_app(config, speech_engine=..., transcribe_engine=...)`
accepts injected stub engines for tests/benchmarks.

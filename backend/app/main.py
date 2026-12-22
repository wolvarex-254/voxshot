"""VoxShot API — voice cloning (Pocket TTS, accent-preserving) + transcription (faster-whisper).

Staging build: run with `uvicorn app.main:app --host 127.0.0.1 --port 5012`.
See README.md for the full contract, env vars and deploy notes.
"""

from __future__ import annotations

import ipaddress
import json
import queue
import re
import shutil
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Header, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Config
from .engines import EngineManager, SpeechEngine, TranscribeEngine
from .media import MediaError, normalize_to_wav, probe_audio, wav_to_mp3
from .ratelimit import RateLimiter
from .store import JobStore, hash_session, is_valid_job_id, iso_z, job_to_public, utc_now

VERSION = "0.1.0"
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")
SPEECH_LANGUAGES = {"en", "sw"}
TRANSCRIBE_LANGUAGES = {"auto", "en", "sw"}

# Process-wide inference lock: even if a second worker were ever started,
# model inference can never run concurrently in this process.
INFERENCE_LOCK = threading.Lock()


class ApiError(Exception):
    def __init__(self, status_code: int, message: str, headers: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.headers = headers or {}


def _error_response(status_code: int, message: str, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status_code, content={"error": message}, headers=headers or {}
    )


def _parse_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


class VoxShotService:
    """Owns the store, engine manager, rate limiter and single worker."""

    def __init__(
        self,
        config: Config,
        speech_engine: SpeechEngine | None = None,
        transcribe_engine: TranscribeEngine | None = None,
    ):
        self.config = config
        config.data_dir.mkdir(parents=True, exist_ok=True)
        config.apply_model_cache_env()
        self.store = JobStore(config.data_dir)
        self.engines = EngineManager(config, speech_engine, transcribe_engine)
        self.rate_limiter = RateLimiter(
            config.rate_hourly_limit,
            config.rate_burst_limit,
            config.rate_burst_window_seconds,
        )
        self._queue: queue.Queue[str] = queue.Queue()
        self._stop = threading.Event()
        self._worker: threading.Thread | None = None
        self._last_cleanup = 0.0

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self.cleanup_expired()
        self._recover_pending()
        if self._worker is None or not self._worker.is_alive():
            self._stop.clear()
            self._worker = threading.Thread(
                target=self._worker_loop, name="voxshot-worker", daemon=True
            )
            self._worker.start()

    def stop(self) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=5)
            self._worker = None
        self.engines.unload()

    def _recover_pending(self) -> None:
        """Re-queue queued jobs after a restart; reset interrupted running jobs."""
        for job in self.store.jobs_with_status(("running", "queued")):
            input_name = job.get("input_name")
            input_path = self.store.job_dir(job["id"]) / input_name if input_name else None
            if input_path is None or not input_path.exists():
                self.store.update_job(
                    job["id"], status="failed",
                    error="Job was interrupted by a server restart and its "
                          "upload is no longer available. Please try again.",
                )
                continue
            if job["status"] == "running":
                self.store.update_job(job["id"], status="queued", error=None)
            self._queue.put(job["id"])

    def enqueue(self, job_id: str) -> None:
        self._queue.put(job_id)

    # -- retention ---------------------------------------------------------
    def cleanup_expired(self) -> int:
        cutoff = iso_z(utc_now() - timedelta(hours=self.config.retention_hours))
        removed = 0
        for job in self.store.expired_jobs(cutoff):
            self._remove_job_files(job["id"])
            if self.store.delete_job(job["id"]):
                removed += 1
        # Orphan job dirs with no DB row (e.g. crash mid-upload): only sweep
        # dirs whose name is a valid job id and which have no row.
        try:
            for child in self.store.jobs_dir.iterdir():
                if child.is_dir() and is_valid_job_id(child.name):
                    if self.store.get_job(child.name) is None:
                        # Skip very fresh dirs: an upload may be in flight.
                        try:
                            age = utc_now().timestamp() - child.stat().st_mtime
                        except OSError:
                            continue
                        if age > 3600:
                            shutil.rmtree(child, ignore_errors=True)
        except OSError:
            pass
        return removed

    def _remove_job_files(self, job_id: str) -> None:
        if is_valid_job_id(job_id):
            shutil.rmtree(self.store.job_dir(job_id), ignore_errors=True)

    def delete_job(self, job: dict[str, Any]) -> None:
        self._remove_job_files(job["id"])
        self.store.delete_job(job["id"])

    # -- worker ------------------------------------------------------------
    def _worker_loop(self) -> None:
        import time

        self._last_cleanup = time.monotonic()
        while not self._stop.is_set():
            try:
                job_id = self._queue.get(timeout=0.5)
            except queue.Empty:
                self.engines.maybe_idle_unload()
                if time.monotonic() - self._last_cleanup >= max(
                    self.config.cleanup_interval_seconds, 30
                ):
                    self._last_cleanup = time.monotonic()
                    try:
                        self.cleanup_expired()
                    except Exception:
                        pass
                continue
            try:
                self._process(job_id)
            except Exception:
                # _process records failures on the job; never kill the worker.
                pass
            finally:
                self._queue.task_done()

    def _process(self, job_id: str) -> None:
        job = self.store.get_job(job_id)
        if job is None or job["status"] not in ("queued", "running"):
            return  # deleted while queued, or already handled
        job_dir = self.store.job_dir(job_id)
        input_name = job.get("input_name")
        input_path = job_dir / input_name if input_name else None

        self.store.update_job(job_id, status="running", error=None)
        try:
            if input_path is None or not input_path.exists():
                raise RuntimeError("The uploaded audio is no longer available.")
            with INFERENCE_LOCK:
                if job["type"] == "speech":
                    self._run_speech(job, job_dir, input_path)
                elif job["type"] == "transcribe":
                    self._run_transcribe(job, input_path)
                else:
                    raise RuntimeError(f"Unknown job type: {job['type']}")
            self.engines.touch()
        except Exception as exc:  # noqa: BLE001 - recorded on the job
            self.store.update_job(
                job_id, status="failed", error=self._friendly_error(job, exc)
            )
        finally:
            # Reference / source audio is deleted as soon as the job ends,
            # success or failure. Only the generated output is retained.
            if input_path is not None:
                input_path.unlink(missing_ok=True)
            (job_dir / "upload.bin").unlink(missing_ok=True)

    def _run_speech(self, job: dict[str, Any], job_dir: Path, reference: Path) -> None:
        output_path = job_dir / "output.wav"
        engine = self.engines.speech_engine(job["language"])
        duration = engine.generate(
            reference_path=reference,
            text=job.get("input_text") or "",
            language=job["language"],
            output_path=output_path,
        )
        if not output_path.exists() or output_path.stat().st_size == 0:
            raise RuntimeError("Speech generation produced no audio.")
        if duration is None:
            try:
                duration = probe_audio(
                    output_path, timeout=self.config.ffprobe_timeout_seconds
                )
            except MediaError:
                duration = None
        # Best-effort MP3 copy; WAV remains the default download.
        wav_to_mp3(output_path, job_dir / "output.mp3",
                   timeout=self.config.ffmpeg_timeout_seconds)
        self.store.update_job(
            job["id"],
            status="completed",
            duration_seconds=duration,
            output_name="output.wav",
            download_name=f"voxshot-{job['id'][:8]}.wav",
            error=None,
        )

    def _run_transcribe(self, job: dict[str, Any], audio_path: Path) -> None:
        engine = self.engines.transcribe_engine()
        result = engine.transcribe(
            audio_path=audio_path,
            language=job["language"],
            timestamps=bool(job.get("timestamps")),
        )
        duration = result.get("durationSeconds") or job.get("duration_seconds")
        self.store.update_job(
            job["id"],
            status="completed",
            language=result.get("language") or job["language"],
            duration_seconds=duration,
            transcript=result.get("transcript") or "",
            segments_json=json.dumps(result.get("segments") or []),
            text_preview=(result.get("transcript") or "")[:120] or None,
            error=None,
        )

    def _friendly_error(self, job: dict[str, Any], exc: Exception) -> str:
        detail = str(exc).strip() or exc.__class__.__name__
        # Strip local paths from anything user-facing.
        detail = detail.replace(str(self.config.data_dir), "<data>")
        detail = detail.replace(str(Path.home()), "<home>")
        detail = detail[:300]
        if job["type"] == "speech":
            return f"Speech generation failed: {detail}"
        return f"Transcription failed: {detail}"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def require_session(header_value: str | None) -> str:
    """Validate X-VoxShot-Session and return its hash (token never stored)."""
    if header_value is None or header_value.strip() == "":
        raise ApiError(401, "Missing X-VoxShot-Session header.")
    token = header_value.strip()
    if not SESSION_RE.match(token):
        raise ApiError(
            400,
            "Invalid X-VoxShot-Session header: use 16-128 characters "
            "(letters, digits, '-' or '_').",
        )
    return hash_session(token)


def client_ip(request: Request, trust_proxy: bool) -> str:
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            try:
                return str(ipaddress.ip_address(first))
            except ValueError:
                pass
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def stream_upload(upload: UploadFile, dst: Path, max_bytes: int) -> int:
    """Stream an upload to disk with a hard size cap. Returns byte count."""
    total = 0
    with dst.open("wb") as out:
        while True:
            chunk = await upload.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                out.close()
                dst.unlink(missing_ok=True)
                raise ApiError(
                    413,
                    f"File is too large: maximum size is "
                    f"{max_bytes // (1024 * 1024)}MB.",
                )
            out.write(chunk)
    if total == 0:
        dst.unlink(missing_ok=True)
        raise ApiError(400, "The uploaded file is empty.")
    return total


# --------------------------------------------------------------------------
# App factory
# --------------------------------------------------------------------------

def create_app(
    config: Config | None = None,
    speech_engine: SpeechEngine | None = None,
    transcribe_engine: TranscribeEngine | None = None,
) -> FastAPI:
    cfg = config or Config.from_env()
    service = VoxShotService(cfg, speech_engine, transcribe_engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        service.start()
        try:
            yield
        finally:
            service.stop()

    app = FastAPI(title="VoxShot API", version=VERSION, lifespan=lifespan)
    app.state.voxshot = service
    app.state.config = cfg

    if cfg.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origins,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["X-VoxShot-Session", "Content-Type"],
            expose_headers=["Content-Disposition"],
        )

    @app.exception_handler(ApiError)
    async def _api_error_handler(_request: Request, exc: ApiError):
        return _error_response(exc.status_code, exc.message, exc.headers)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error_handler(_request: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        if exc.status_code == 404:
            message = "Not found."
        return _error_response(exc.status_code, message)

    @app.exception_handler(RequestValidationError)
    async def _validation_handler(_request: Request, exc: RequestValidationError):
        errors = exc.errors()
        first = errors[0] if errors else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        msg = first.get("msg", "Invalid request.")
        return _error_response(422, f"{loc}: {msg}" if loc else msg)

    def check_rate_limit(request: Request) -> None:
        allowed, retry_after = service.rate_limiter.check_and_record(
            client_ip(request, cfg.trust_proxy)
        )
        if not allowed:
            raise ApiError(
                429,
                "Too many jobs created from this IP. Please wait and try again.",
                headers={"Retry-After": str(retry_after)},
            )

    # -- health ------------------------------------------------------------
    @app.get("/api/health")
    async def health():
        return {
            "status": "ok",
            "service": "voxshot",
            "version": VERSION,
            "fakeEngines": cfg.fake_engines,
            "speechEngine": service.engines.speech_engine_name,
            "transcribeEngine": service.engines.transcribe_engine_name,
            "multilingualEnabled": False,
            "loadedModel": service.engines.loaded_model,
            "loadedModels": service.engines.loaded_models,
            "activeJobs": service.store.count_queued(),
        }

    @app.get("/")
    async def root():
        return {"service": "voxshot", "version": VERSION, "health": "/api/health"}

    # -- speech ------------------------------------------------------------
    @app.post("/api/speech", status_code=202)
    async def create_speech(
        request: Request,
        reference: UploadFile | None = File(None),
        file: UploadFile | None = File(None),
        text: str = Form(""),
        language: str = Form("en"),
        consent: str = Form(""),
        x_voxshot_session: str | None = Header(None, alias="X-VoxShot-Session"),
    ):
        session_hash = require_session(x_voxshot_session)
        upload = reference or file
        if upload is None:
            raise ApiError(400, "A reference voice file is required (field: reference).")
        if not _parse_bool(consent):
            raise ApiError(
                400,
                "Consent is required: confirm you have permission to clone "
                "this voice (consent=true).",
            )
        language = (language or "en").strip().lower()
        if language == "auto":  # UI toggle alias; Pocket speech is English
            language = "en"
        if language not in SPEECH_LANGUAGES:
            raise ApiError(400, "Language must be 'en' or 'sw' for speech.")
        if language == "sw":
            raise ApiError(
                400,
                "Swahili speech is not enabled yet. English speech (accent "
                "preserved) and Swahili transcription are available.",
            )
        text = (text or "").strip()
        if not text:
            raise ApiError(400, "Text to speak is required.")
        if len(text) > cfg.max_text_chars:
            raise ApiError(
                400, f"Text is too long: maximum {cfg.max_text_chars} characters."
            )

        check_rate_limit(request)

        job_id = str(uuid.uuid4())
        job_dir = service.store.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        try:
            raw_path = job_dir / "upload.bin"
            await stream_upload(upload, raw_path, cfg.reference_max_bytes)
            duration = probe_audio(raw_path, timeout=cfg.ffprobe_timeout_seconds)
            if duration < cfg.reference_min_seconds:
                raise ApiError(
                    400,
                    f"Reference voice is too short ({duration:.1f}s): "
                    f"record {cfg.reference_min_seconds:.0f}-"
                    f"{cfg.reference_max_seconds:.0f} seconds of clean speech.",
                )
            if duration > cfg.reference_max_seconds:
                raise ApiError(
                    400,
                    f"Reference voice is too long ({duration:.1f}s): "
                    f"maximum {cfg.reference_max_seconds:.0f} seconds.",
                )
            reference_path = job_dir / "reference.wav"
            normalize_to_wav(raw_path, reference_path, 24000,
                             timeout=cfg.ffmpeg_timeout_seconds)
            raw_path.unlink(missing_ok=True)
        except ApiError:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        except MediaError as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise ApiError(400, str(exc)) from exc

        job = service.store.create_job(
            job_id=job_id,
            session_hash=session_hash,
            job_type="speech",
            language=language,
            text_preview=text[:120],
            input_text=text,
            input_name="reference.wav",
        )
        service.enqueue(job_id)
        return JSONResponse(status_code=202, content=job_to_public(job))

    # -- transcribe ----------------------------------------------------------
    @app.post("/api/transcribe", status_code=202)
    async def create_transcribe(
        request: Request,
        file: UploadFile | None = File(None),
        audio: UploadFile | None = File(None),
        language: str = Form("auto"),
        timestamps: str = Form("false"),
        x_voxshot_session: str | None = Header(None, alias="X-VoxShot-Session"),
    ):
        session_hash = require_session(x_voxshot_session)
        upload = file or audio
        if upload is None:
            raise ApiError(400, "An audio/video file is required (field: file).")
        language = (language or "auto").strip().lower()
        if language not in TRANSCRIBE_LANGUAGES:
            raise ApiError(400, "Language must be 'auto', 'en' or 'sw' for transcription.")
        want_timestamps = _parse_bool(timestamps)

        check_rate_limit(request)

        job_id = str(uuid.uuid4())
        job_dir = service.store.job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)
        try:
            raw_path = job_dir / "upload.bin"
            await stream_upload(upload, raw_path, cfg.transcribe_max_bytes)
            duration = probe_audio(raw_path, timeout=cfg.ffprobe_timeout_seconds)
            if duration > cfg.transcribe_max_seconds:
                raise ApiError(
                    400,
                    f"Audio is too long ({duration / 60:.1f} minutes): "
                    f"maximum {cfg.transcribe_max_seconds / 60:.0f} minutes.",
                )
            audio_path = job_dir / "input.wav"
            normalize_to_wav(raw_path, audio_path, 16000,
                             timeout=cfg.ffmpeg_timeout_seconds)
            raw_path.unlink(missing_ok=True)
        except ApiError:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise
        except MediaError as exc:
            shutil.rmtree(job_dir, ignore_errors=True)
            raise ApiError(400, str(exc)) from exc

        job = service.store.create_job(
            job_id=job_id,
            session_hash=session_hash,
            job_type="transcribe",
            language=language,
            timestamps=want_timestamps,
            duration_seconds=duration,
            input_name="input.wav",
        )
        service.enqueue(job_id)
        return JSONResponse(status_code=202, content=job_to_public(job))

    # -- jobs --------------------------------------------------------------
    def get_own_job(job_id: str, session_header: str | None) -> dict[str, Any]:
        session_hash = require_session(session_header)
        job = service.store.get_job_for_session(job_id, session_hash)
        if job is None:
            # Another session's job is indistinguishable from a missing one.
            raise ApiError(404, "Job not found.")
        return job

    @app.get("/api/jobs")
    async def list_jobs(
        limit: int = 50,
        x_voxshot_session: str | None = Header(None, alias="X-VoxShot-Session"),
    ):
        session_hash = require_session(x_voxshot_session)
        jobs = service.store.list_jobs(session_hash, limit=limit)
        public = [job_to_public(j) for j in jobs]
        return {"jobs": public, "count": len(public)}

    @app.get("/api/jobs/{job_id}")
    async def get_job(
        job_id: str,
        x_voxshot_session: str | None = Header(None, alias="X-VoxShot-Session"),
    ):
        return job_to_public(get_own_job(job_id, x_voxshot_session))

    @app.get("/api/jobs/{job_id}/file")
    async def get_job_file(
        job_id: str,
        format: str = "wav",
        x_voxshot_session: str | None = Header(None, alias="X-VoxShot-Session"),
    ):
        job = get_own_job(job_id, x_voxshot_session)
        fmt = (format or "wav").strip().lower()
        if fmt not in {"wav", "mp3"}:
            raise ApiError(400, "Format must be 'wav' or 'mp3'.")
        if job["type"] != "speech" or job["status"] != "completed":
            raise ApiError(404, "No generated audio file for this job.")
        job_dir = service.store.job_dir(job_id)
        path = job_dir / f"output.{fmt}"
        if not path.exists():
            raise ApiError(404, "Generated audio file not found.")
        download_name = f"voxshot-{job_id[:8]}.{fmt}"
        return FileResponse(
            path,
            media_type="audio/wav" if fmt == "wav" else "audio/mpeg",
            filename=download_name,
        )

    @app.delete("/api/jobs/{job_id}")
    async def delete_job(
        job_id: str,
        x_voxshot_session: str | None = Header(None, alias="X-VoxShot-Session"),
    ):
        job = get_own_job(job_id, x_voxshot_session)
        if job["status"] == "running":
            raise ApiError(409, "This job is currently running and cannot be deleted yet.")
        service.delete_job(job)
        return {"deleted": True, "id": job_id}

    return app


_app: FastAPI | None = None


def __getattr__(name: str) -> Any:
    # Lazy module-level `app` for `uvicorn app.main:app`: importing this
    # module (tests, tooling) must not create the data dir / DB as a
    # side effect.
    global _app
    if name == "app":
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    import uvicorn

    _main_app = create_app()
    _cfg = _main_app.state.config
    uvicorn.run(_main_app, host=_cfg.host, port=_cfg.port, workers=1)

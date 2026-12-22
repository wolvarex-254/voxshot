"""VoxShot backend configuration (environment-driven).

All settings can be overridden with VOXSHOT_* environment variables; see
.env.example / README.md. HF_HOME is honoured as the model cache location
(Hugging Face convention) and VOXSHOT_MODEL_CACHE_DIR is an alias for it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Config:
    # Server
    host: str = "127.0.0.1"
    port: int = 5012
    cors_origins: list[str] = field(default_factory=list)
    trust_proxy: bool = False

    # Storage / models
    data_dir: Path = field(default_factory=lambda: BACKEND_DIR / "data")
    model_cache_dir: Path | None = None  # -> HF_HOME when set
    fake_engines: bool = False
    # Staged Pocket TTS cloning weights (gated on HF; no token on the VPS).
    pocket_weights_path: Path | None = None
    # faster-whisper download_root; defaults to <model_cache_dir>/faster-whisper.
    # Set separately when HF_HOME points at the Pocket tokenizer cache.
    whisper_cache_dir: Path | None = None
    device: str = "cpu"
    whisper_model: str = "base"
    whisper_compute_type: str = "int8"
    whisper_beam_size: int = 5
    whisper_cpu_threads: int = 4  # best measured on the VPS (see BENCHMARK.md)
    torch_threads: int = 6  # Pocket TTS CPU threads (VPS has 6 cores)
    model_idle_unload_seconds: int = 900  # 0 = keep loaded

    # Caps
    max_text_chars: int = 500
    reference_min_seconds: float = 5.0
    reference_max_seconds: float = 30.0
    reference_max_bytes: int = 10 * 1024 * 1024
    transcribe_max_bytes: int = 25 * 1024 * 1024
    transcribe_max_seconds: float = 180.0

    # Rate limits (per IP, job-creation attempts)
    rate_hourly_limit: int = 10
    rate_burst_limit: int = 3
    rate_burst_window_seconds: int = 60

    # Retention / cleanup
    retention_hours: float = 24.0
    cleanup_interval_seconds: int = 3600

    # Media subprocess timeouts
    ffprobe_timeout_seconds: int = 30
    ffmpeg_timeout_seconds: int = 120

    @classmethod
    def from_env(cls) -> "Config":
        data_dir_raw = os.environ.get("VOXSHOT_DATA_DIR", "").strip()
        data_dir = Path(data_dir_raw).expanduser() if data_dir_raw else BACKEND_DIR / "data"
        if not data_dir.is_absolute():
            data_dir = (BACKEND_DIR / data_dir).resolve()

        cache_raw = (
            os.environ.get("VOXSHOT_MODEL_CACHE_DIR", "").strip()
            or os.environ.get("VOXSHOT_HF_HOME", "").strip()
            or os.environ.get("HF_HOME", "").strip()
        )
        model_cache_dir = Path(cache_raw).expanduser() if cache_raw else None

        pocket_raw = os.environ.get("VOXSHOT_POCKET_WEIGHTS_PATH", "").strip()
        pocket_weights_path = Path(pocket_raw).expanduser() if pocket_raw else None
        whisper_cache_raw = os.environ.get("VOXSHOT_WHISPER_CACHE_DIR", "").strip()
        whisper_cache_dir = (
            Path(whisper_cache_raw).expanduser() if whisper_cache_raw else None
        )

        cors_raw = os.environ.get("VOXSHOT_CORS_ORIGINS", "").strip()
        cors_origins = [o.strip() for o in cors_raw.split(",") if o.strip()]

        return cls(
            host=os.environ.get("VOXSHOT_HOST", "127.0.0.1").strip() or "127.0.0.1",
            port=_env_int("VOXSHOT_PORT", 5012),
            cors_origins=cors_origins,
            trust_proxy=_env_bool("VOXSHOT_TRUST_PROXY", False),
            data_dir=data_dir,
            model_cache_dir=model_cache_dir,
            fake_engines=_env_bool("VOXSHOT_FAKE_ENGINES", False),
            pocket_weights_path=pocket_weights_path,
            whisper_cache_dir=whisper_cache_dir,
            device=os.environ.get("VOXSHOT_DEVICE", "cpu").strip() or "cpu",
            whisper_model=os.environ.get("VOXSHOT_WHISPER_MODEL", "base").strip() or "base",
            whisper_compute_type=(
                os.environ.get("VOXSHOT_WHISPER_COMPUTE_TYPE", "int8").strip() or "int8"
            ),
            whisper_beam_size=_env_int("VOXSHOT_WHISPER_BEAM_SIZE", 5),
            whisper_cpu_threads=_env_int("VOXSHOT_WHISPER_CPU_THREADS", 4),
            torch_threads=_env_int("VOXSHOT_TORCH_THREADS", 6),
            model_idle_unload_seconds=_env_int("VOXSHOT_MODEL_IDLE_UNLOAD_SECONDS", 900),
            max_text_chars=_env_int("VOXSHOT_MAX_TEXT_CHARS", 500),
            reference_min_seconds=_env_float("VOXSHOT_REFERENCE_MIN_SECONDS", 5.0),
            reference_max_seconds=_env_float("VOXSHOT_REFERENCE_MAX_SECONDS", 30.0),
            reference_max_bytes=_env_int("VOXSHOT_REFERENCE_MAX_MB", 10) * 1024 * 1024,
            transcribe_max_bytes=_env_int("VOXSHOT_TRANSCRIBE_MAX_MB", 25) * 1024 * 1024,
            transcribe_max_seconds=_env_float("VOXSHOT_TRANSCRIBE_MAX_SECONDS", 180.0),
            rate_hourly_limit=_env_int("VOXSHOT_RATE_HOURLY_LIMIT", 10),
            rate_burst_limit=_env_int("VOXSHOT_RATE_BURST_LIMIT", 3),
            rate_burst_window_seconds=_env_int("VOXSHOT_RATE_BURST_WINDOW_SECONDS", 60),
            retention_hours=_env_float("VOXSHOT_RETENTION_HOURS", 24.0),
            cleanup_interval_seconds=_env_int("VOXSHOT_CLEANUP_INTERVAL_SECONDS", 3600),
            ffprobe_timeout_seconds=_env_int("VOXSHOT_FFPROBE_TIMEOUT_SECONDS", 30),
            ffmpeg_timeout_seconds=_env_int("VOXSHOT_FFMPEG_TIMEOUT_SECONDS", 120),
        )

    def apply_model_cache_env(self) -> None:
        """Point HF_HOME at the configured cache before any model import/load."""
        if self.model_cache_dir is not None:
            self.model_cache_dir.mkdir(parents=True, exist_ok=True)
            os.environ["HF_HOME"] = str(self.model_cache_dir)
        if self.pocket_weights_path is not None:
            # Weights + tokenizer are staged locally; never reach for HF.
            os.environ.setdefault("HF_HUB_OFFLINE", "1")

"""Inference engines: Pocket TTS (speech) + faster-whisper (transcribe).

Pocket TTS (Kyutai, 100M) replaced Chatterbox Nano on 2026-12-22 after a
blind A/B: Pocket preserves the reference speaker's accent (Nano washed a
Kenyan accent out to clean American), generates at RTF ~0.4-0.5 (Nano
~2-4) and peaks at ~1.7GiB RSS (Nano ~4.1GiB). Weights are CC-BY-4.0 —
attribution lives in the frontend footer/docs.

Everything heavy is imported lazily inside the engine classes, so importing
this module (and running the API/tests with fake engines) never pulls in
torch / pocket_tts / faster-whisper.

EngineManager guarantees:
- models load on demand, only when a job of that kind runs
- Pocket (~1.7GiB) and Whisper base int8 (~0.6GiB) are light enough to stay
  resident together (~2.5GiB total with overhead vs ~6GiB available on the
  VPS), so there is no swap between kinds — that removes the old
  model-reload penalty when alternating clone/transcribe jobs
- both idle-unload after VOXSHOT_MODEL_IDLE_UNLOAD_SECONDS (worker-driven)
Inference itself is serialised by the single worker thread + a process-wide
lock in the service layer; engines are never called concurrently.
"""

from __future__ import annotations

import gc
import math
import re
import struct
import time
import wave
from pathlib import Path
from typing import Any, Protocol

from .config import Config


class SpeechEngine(Protocol):
    def generate(
        self, *, reference_path: Path, text: str, language: str, output_path: Path
    ) -> float | None:
        """Write generated speech WAV to output_path; return duration or None."""
        ...


class TranscribeEngine(Protocol):
    def transcribe(
        self, *, audio_path: Path, language: str, timestamps: bool
    ) -> dict[str, Any]:
        """Return {transcript, segments, language, durationSeconds}."""
        ...


# --------------------------------------------------------------------------
# Text chunking + loudness (pure stdlib/numpy-free helpers, unit-tested)
# --------------------------------------------------------------------------

# Pocket handles a sentence comfortably; long single calls risk prosody
# drift, so text is split into sentence chunks and stitched with a short
# pause. 500-char cap => at most a handful of chunks.
MAX_CHUNK_CHARS = 220
CHUNK_PAUSE_SECONDS = 0.25
# Pocket output is hot (peaks around -3dBFS, much louder than Nano was).
# Normalise peak to -1dBFS so downloads don't clip on playback.
TARGET_PEAK = 10 ** (-1.0 / 20.0)  # ≈ 0.891


def split_text_chunks(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    """Split text into sentence chunks of at most max_chars characters."""
    text = " ".join((text or "").split())
    if not text:
        return []
    sentences = re.findall(r"[^.!?…]+[.!?…]*", text)
    chunks: list[str] = []
    current = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        # A single over-long sentence is hard-split on word boundaries.
        while len(sentence) > max_chars:
            cut = sentence.rfind(" ", 0, max_chars + 1)
            if cut <= 0:
                cut = max_chars
            piece, sentence = sentence[:cut].strip(), sentence[cut:].strip()
            if current:
                chunks.append(current)
                current = ""
            if piece:
                chunks.append(piece)
        if not sentence:
            continue
        if current and len(current) + 1 + len(sentence) > max_chars:
            chunks.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        chunks.append(current)
    return chunks or [text[:max_chars]]


def normalize_peak(samples: Any, target: float = TARGET_PEAK) -> Any:
    """Scale float samples so the peak hits `target` (no-op if silent)."""
    import numpy as np

    audio = np.asarray(samples, dtype=np.float32).reshape(-1)
    peak = float(np.max(np.abs(audio))) if audio.size else 0.0
    if peak <= 0.0:
        return audio
    return (audio * (target / peak)).astype(np.float32)


# --------------------------------------------------------------------------
# Fake engines (tests / VOXSHOT_FAKE_ENGINES=1) — stdlib only
# --------------------------------------------------------------------------

class FakeSpeechEngine:
    """Writes a 1s 440Hz tone WAV instead of cloning a voice."""

    kind = "fake-speech"

    def generate(self, *, reference_path: Path, text: str, language: str,
                 output_path: Path) -> float:
        sample_rate = 24000
        seconds = 1.0
        frames = int(sample_rate * seconds)
        with wave.open(str(output_path), "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(sample_rate)
            buf = bytearray()
            for i in range(frames):
                value = int(0.3 * 32767 * math.sin(2 * math.pi * 440 * i / sample_rate))
                buf += struct.pack("<h", value)
            wav.writeframes(bytes(buf))
        return seconds

    def unload(self) -> None:
        pass


class FakeTranscribeEngine:
    kind = "fake-transcribe"

    def transcribe(self, *, audio_path: Path, language: str,
                   timestamps: bool) -> dict[str, Any]:
        detected = "en" if language == "auto" else language
        transcript = "This is a fake transcript from the VoxShot test engine."
        segments = (
            [{"start": 0.0, "end": 2.0, "text": transcript}] if timestamps else []
        )
        return {
            "transcript": transcript,
            "segments": segments,
            "language": detected,
            "durationSeconds": None,
        }

    def unload(self) -> None:
        pass


# --------------------------------------------------------------------------
# Real engines (lazy imports; CPU)
# --------------------------------------------------------------------------

class PocketTTSEngine:
    """English voice cloning with accent preservation: Kyutai Pocket TTS.

    Weights are gated on Hugging Face, so production loads them from a
    staged local file (VOXSHOT_POCKET_WEIGHTS_PATH) via a generated config
    identical to the packaged english.yaml with weights_path repointed —
    no HF token ever lives on the VPS. HF_HUB_OFFLINE=1 is set by config.
    """

    kind = "pocket-tts"

    def __init__(self, config: Config):
        self._config = config
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            self._config.apply_model_cache_env()
            import torch

            if self._config.torch_threads > 0:
                torch.set_num_threads(self._config.torch_threads)
            from pocket_tts import TTSModel

            weights = self._config.pocket_weights_path
            if weights is not None and Path(weights).exists():
                config_path = self._write_local_config(Path(weights))
                self._model = TTSModel.load_model(config=str(config_path))
            else:
                # Falls back to the packaged config (needs HF access to the
                # gated repo). Production always sets the staged weights.
                self._model = TTSModel.load_model()
            if not getattr(self._model, "has_voice_cloning", False):
                self._model = None
                raise RuntimeError(
                    "Pocket TTS loaded without voice-cloning weights; "
                    "check VOXSHOT_POCKET_WEIGHTS_PATH."
                )
        return self._model

    def _write_local_config(self, weights: Path) -> Path:
        """Packaged english.yaml with weights_path -> staged local file."""
        import pocket_tts

        pkg = Path(pocket_tts.__file__).parent
        cfg = (pkg / "config" / "english.yaml").read_text()
        cfg = re.sub(
            r"^weights_path:.*$",
            f"weights_path: {weights}",
            cfg,
            count=1,
            flags=re.MULTILINE,
        )
        if str(weights) not in cfg:
            raise RuntimeError("Could not build Pocket TTS local config.")
        # Cache beside the weights if writable, else in the data dir.
        for candidate in (weights.parent / "english_clone.yaml",
                          self._config.data_dir / "pocket_english_clone.yaml"):
            try:
                candidate.parent.mkdir(parents=True, exist_ok=True)
                candidate.write_text(cfg)
                return candidate
            except OSError:
                continue
        raise RuntimeError("Could not write Pocket TTS local config.")

    def generate(self, *, reference_path: Path, text: str, language: str,
                 output_path: Path) -> float | None:
        import numpy as np
        import soundfile as sf

        model = self._load()
        sample_rate = int(getattr(model, "sample_rate", 24000))
        # Voice state is derived per job from the reference and dropped with
        # it — never cached across jobs/sessions (privacy unchanged).
        state = model.get_state_for_audio_prompt(str(reference_path))
        chunks = split_text_chunks(text)
        pieces: list[Any] = []
        pause = np.zeros(int(sample_rate * CHUNK_PAUSE_SECONDS), dtype=np.float32)
        for index, chunk in enumerate(chunks):
            audio = model.generate_audio(state, chunk)
            samples = (
                audio.detach().cpu().float().numpy()
                if hasattr(audio, "detach") else np.asarray(audio, dtype=np.float32)
            )
            pieces.append(np.asarray(samples, dtype=np.float32).reshape(-1))
            if index < len(chunks) - 1:
                pieces.append(pause)
        combined = np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
        combined = normalize_peak(combined)
        sf.write(str(output_path), combined, sample_rate, subtype="PCM_16")
        return len(combined) / float(sample_rate) if sample_rate else None

    def unload(self) -> None:
        self._model = None
        gc.collect()


class FasterWhisperEngine:
    """Transcription: faster-whisper base, int8, CPU (configurable)."""

    kind = "faster-whisper"

    def __init__(self, config: Config):
        self._config = config
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            self._config.apply_model_cache_env()
            from faster_whisper import WhisperModel

            kwargs: dict[str, Any] = {
                "device": self._config.device,
                "compute_type": self._config.whisper_compute_type,
            }
            if self._config.whisper_cpu_threads > 0:
                kwargs["cpu_threads"] = self._config.whisper_cpu_threads
            if self._config.whisper_cache_dir is not None:
                kwargs["download_root"] = str(self._config.whisper_cache_dir)
            elif self._config.model_cache_dir is not None:
                kwargs["download_root"] = str(
                    self._config.model_cache_dir / "faster-whisper"
                )
            self._model = WhisperModel(self._config.whisper_model, **kwargs)
        return self._model

    def transcribe(self, *, audio_path: Path, language: str,
                   timestamps: bool) -> dict[str, Any]:
        model = self._load()
        segments_iter, info = model.transcribe(
            str(audio_path),
            language=None if language == "auto" else language,
            beam_size=self._config.whisper_beam_size,
            vad_filter=True,
        )
        segments: list[dict[str, Any]] = []
        parts: list[str] = []
        for seg in segments_iter:  # generator: iterating runs inference
            text = (seg.text or "").strip()
            if text:
                parts.append(text)
            if timestamps:
                segments.append(
                    {
                        "start": round(float(seg.start), 3),
                        "end": round(float(seg.end), 3),
                        "text": text,
                    }
                )
        return {
            "transcript": " ".join(parts).strip(),
            "segments": segments,
            "language": getattr(info, "language", None) or language,
            "durationSeconds": getattr(info, "duration", None),
        }

    def unload(self) -> None:
        self._model = None
        gc.collect()


# --------------------------------------------------------------------------
# Manager: speech + transcribe resident together, idle-unload both
# --------------------------------------------------------------------------

class EngineManager:
    def __init__(
        self,
        config: Config,
        speech_engine: SpeechEngine | None = None,
        transcribe_engine: TranscribeEngine | None = None,
    ):
        self.config = config
        self._injected_speech = speech_engine
        self._injected_transcribe = transcribe_engine
        self._speech: Any = None
        self._transcribe: Any = None
        self._last_used = 0.0

    @property
    def loaded_models(self) -> list[str]:
        loaded = []
        if self._speech is not None:
            loaded.append(getattr(self._speech, "kind", "speech"))
        if self._transcribe is not None:
            loaded.append(getattr(self._transcribe, "kind", "transcribe"))
        return loaded

    @property
    def loaded_model(self) -> str | None:
        # Back-compat for the health payload's original field.
        loaded = self.loaded_models
        return "+".join(loaded) if loaded else None

    @property
    def speech_engine_name(self) -> str:
        if self._injected_speech is not None:
            return getattr(self._injected_speech, "kind", "injected-speech")
        return FakeSpeechEngine.kind if self.config.fake_engines else PocketTTSEngine.kind

    @property
    def transcribe_engine_name(self) -> str:
        if self._injected_transcribe is not None:
            return getattr(self._injected_transcribe, "kind", "injected-transcribe")
        return (
            FakeTranscribeEngine.kind
            if self.config.fake_engines
            else FasterWhisperEngine.kind
        )

    def speech_engine(self, language: str) -> SpeechEngine:
        # Pocket English is the only speech path; Swahili speech is rejected
        # at the API layer (no Swahili Pocket model).
        self._last_used = time.monotonic()
        if self._injected_speech is not None:
            return self._injected_speech
        if self._speech is None:
            self._speech = (
                FakeSpeechEngine() if self.config.fake_engines
                else PocketTTSEngine(self.config)
            )
        return self._speech

    def transcribe_engine(self) -> TranscribeEngine:
        self._last_used = time.monotonic()
        if self._injected_transcribe is not None:
            return self._injected_transcribe
        if self._transcribe is None:
            self._transcribe = (
                FakeTranscribeEngine() if self.config.fake_engines
                else FasterWhisperEngine(self.config)
            )
        return self._transcribe

    def touch(self) -> None:
        self._last_used = time.monotonic()

    def maybe_idle_unload(self) -> None:
        limit = self.config.model_idle_unload_seconds
        if (
            limit > 0
            and (self._speech is not None or self._transcribe is not None)
            and self._last_used
            and time.monotonic() - self._last_used >= limit
        ):
            self.unload()

    def unload(self) -> None:
        for engine in (self._speech, self._transcribe):
            unload = getattr(engine, "unload", None)
            if callable(unload):
                try:
                    unload()
                except Exception:
                    pass
        self._speech = None
        self._transcribe = None
        gc.collect()

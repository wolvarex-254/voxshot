"""Inference engines: Chatterbox (speech) + faster-whisper (transcribe).

Everything heavy is imported lazily inside the engine classes, so importing
this module (and running the API/tests with fake engines) never pulls in
torch / chatterbox / faster-whisper.

EngineManager guarantees:
- models load on demand, only when a job of that kind runs
- switching kinds unloads the previous model first, so Chatterbox and
  Whisper are not resident at the same time
- idle unload after VOXSHOT_MODEL_IDLE_UNLOAD_SECONDS (worker-driven)
Inference itself is serialised by the single worker thread + a process-wide
lock in the service layer; engines are never called concurrently.
"""

from __future__ import annotations

import gc
import math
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
# Fake engines (tests / VOXSHOT_FAKE_ENGINES=1) — stdlib only
# --------------------------------------------------------------------------

class FakeSpeechEngine:
    """Writes a 1s 440Hz tone WAV instead of cloning a voice."""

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


class FakeTranscribeEngine:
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


# --------------------------------------------------------------------------
# Real engines (lazy imports; CPU)
# --------------------------------------------------------------------------

def _save_wav_tensor(wav: Any, sample_rate: int, output_path: Path) -> float | None:
    """Save a (1, samples) / (samples,) torch tensor as WAV via soundfile."""
    import soundfile as sf  # lazy: only needed for real generation

    audio = wav.detach().cpu().float().numpy() if hasattr(wav, "detach") else wav
    # Chatterbox returns (1, samples); soundfile wants (samples,) or
    # (samples, channels).
    if getattr(audio, "ndim", 1) == 2:
        audio = audio[0] if audio.shape[0] == 1 else audio.T
    sf.write(str(output_path), audio, int(sample_rate))
    try:
        return len(audio) / float(sample_rate)
    except Exception:
        return None


class ChatterboxNanoEngine:
    """English voice cloning: Chatterbox Nano (110M) via Turbo class."""

    kind = "chatterbox-nano"

    def __init__(self, config: Config):
        self._config = config
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            self._config.apply_model_cache_env()
            import torch

            if self._config.torch_threads > 0:
                torch.set_num_threads(self._config.torch_threads)
            from chatterbox.tts_turbo import ChatterboxTurboTTS

            self._model = ChatterboxTurboTTS.from_pretrained(
                device=self._config.device, nano=True
            )
        return self._model

    def generate(self, *, reference_path: Path, text: str, language: str,
                 output_path: Path) -> float | None:
        model = self._load()
        wav = model.generate(text, audio_prompt_path=str(reference_path))
        return _save_wav_tensor(wav, int(getattr(model, "sr", 24000)), output_path)

    def unload(self) -> None:
        self._model = None
        gc.collect()


class ChatterboxMultilingualEngine:
    """Multilingual (incl. Swahili) via ChatterboxMultilingualTTS v3.

    Only constructed when VOXSHOT_ENABLE_MULTILINGUAL=1.
    """

    kind = "chatterbox-multilingual-v3"

    def __init__(self, config: Config):
        self._config = config
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            self._config.apply_model_cache_env()
            import torch

            if self._config.torch_threads > 0:
                torch.set_num_threads(self._config.torch_threads)
            from chatterbox.mtl_tts import ChatterboxMultilingualTTS

            self._model = ChatterboxMultilingualTTS.from_pretrained(
                device=self._config.device, t3_model="v3"
            )
        return self._model

    def generate(self, *, reference_path: Path, text: str, language: str,
                 output_path: Path) -> float | None:
        model = self._load()
        wav = model.generate(
            text, language_id=language, audio_prompt_path=str(reference_path)
        )
        return _save_wav_tensor(wav, int(getattr(model, "sr", 24000)), output_path)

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
            if self._config.model_cache_dir is not None:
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
# Manager: one resident model at a time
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
        self._current: Any = None
        self._current_kind: str | None = None
        self._last_used = 0.0

    @property
    def loaded_model(self) -> str | None:
        return self._current_kind

    def _swap_to(self, kind: str, factory) -> Any:
        if self._current is not None and self._current_kind == kind:
            self._last_used = time.monotonic()
            return self._current
        self.unload()
        engine = factory()
        self._current = engine
        self._current_kind = kind
        self._last_used = time.monotonic()
        return engine

    def speech_engine(self, language: str) -> SpeechEngine:
        if self._injected_speech is not None:
            self._last_used = time.monotonic()
            return self._injected_speech
        if self.config.fake_engines:
            return self._swap_to("fake-speech", FakeSpeechEngine)
        if language == "sw":
            return self._swap_to(
                ChatterboxMultilingualEngine.kind,
                lambda: ChatterboxMultilingualEngine(self.config),
            )
        return self._swap_to(
            ChatterboxNanoEngine.kind,
            lambda: ChatterboxNanoEngine(self.config),
        )

    def transcribe_engine(self) -> TranscribeEngine:
        if self._injected_transcribe is not None:
            self._last_used = time.monotonic()
            return self._injected_transcribe
        if self.config.fake_engines:
            return self._swap_to("fake-transcribe", FakeTranscribeEngine)
        return self._swap_to(
            FasterWhisperEngine.kind,
            lambda: FasterWhisperEngine(self.config),
        )

    def touch(self) -> None:
        self._last_used = time.monotonic()

    def maybe_idle_unload(self) -> None:
        limit = self.config.model_idle_unload_seconds
        if (
            limit > 0
            and self._current is not None
            and self._last_used
            and time.monotonic() - self._last_used >= limit
        ):
            self.unload()

    def unload(self) -> None:
        if self._current is not None:
            unload = getattr(self._current, "unload", None)
            if callable(unload):
                try:
                    unload()
                except Exception:
                    pass
            self._current = None
            self._current_kind = None
            gc.collect()

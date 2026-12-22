"""Pocket engine helpers + manager behaviour (no models required)."""

from __future__ import annotations

import pytest

from app.config import Config
from app.engines import (
    EngineManager,
    FakeSpeechEngine,
    FakeTranscribeEngine,
    PocketTTSEngine,
    normalize_peak,
    split_text_chunks,
)


# -- chunking ------------------------------------------------------------------

def test_split_short_text_single_chunk():
    assert split_text_chunks("Hello from VoxShot.") == ["Hello from VoxShot."]


def test_split_sentences_pack_under_cap():
    text = " ".join(["This is a sentence about Nairobi."] * 20)  # ~680 chars
    chunks = split_text_chunks(text, max_chars=220)
    assert len(chunks) > 1
    assert all(len(c) <= 220 for c in chunks)
    assert " ".join(chunks) == text


def test_split_500_char_job():
    text = ("Karibu sana, welcome to VoxShot. " * 15)[:500].strip()
    chunks = split_text_chunks(text)
    assert chunks
    assert all(len(c) <= 220 for c in chunks)


def test_split_overlong_sentence_on_words():
    text = "word " * 120  # 600 chars, no sentence punctuation
    chunks = split_text_chunks(text.strip(), max_chars=220)
    assert len(chunks) > 1
    assert all(len(c) <= 220 for c in chunks)


def test_split_empty():
    assert split_text_chunks("") == []
    assert split_text_chunks("   ") == []


# -- loudness --------------------------------------------------------------------

def test_normalize_peak_hits_target():
    np = pytest.importorskip("numpy")
    hot = np.array([0.0, 0.72, -0.5, 0.1], dtype=np.float32)  # peak ~-2.8dB
    out = normalize_peak(hot)
    assert float(np.max(np.abs(out))) == pytest.approx(10 ** (-1 / 20), rel=1e-5)


def test_normalize_peak_silent_unchanged():
    np = pytest.importorskip("numpy")
    silent = np.zeros(8, dtype=np.float32)
    assert float(np.max(np.abs(normalize_peak(silent)))) == 0.0


# -- manager -----------------------------------------------------------------------

def test_manager_keeps_both_resident(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", fake_engines=True,
                 model_idle_unload_seconds=0)
    manager = EngineManager(cfg)
    speech = manager.speech_engine("en")
    transcribe = manager.transcribe_engine()
    assert isinstance(speech, FakeSpeechEngine)
    assert isinstance(transcribe, FakeTranscribeEngine)
    # No swap: asking for one kind must not unload the other.
    assert manager.speech_engine("en") is speech
    assert manager.transcribe_engine() is transcribe
    assert manager.loaded_models == ["fake-speech", "fake-transcribe"]
    assert manager.loaded_model == "fake-speech+fake-transcribe"
    manager.unload()
    assert manager.loaded_models == []
    assert manager.loaded_model is None


def test_manager_engine_names_real(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", fake_engines=False)
    manager = EngineManager(cfg)
    assert manager.speech_engine_name == PocketTTSEngine.kind == "pocket-tts"
    assert manager.transcribe_engine_name == "faster-whisper"
    assert manager.loaded_models == []  # nothing loaded until a job runs

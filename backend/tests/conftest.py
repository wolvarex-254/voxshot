"""Shared fixtures: fake-engine app in a temp data dir + ffmpeg audio clips."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Config
from app.main import create_app

SESSION_A = "test-session-aaaa-1111"
SESSION_B = "test-session-bbbb-2222"


def make_config(tmp_path: Path, **overrides) -> Config:
    cfg = Config(
        data_dir=tmp_path / "data",
        fake_engines=True,
        # Generous limits by default; the rate-limit test overrides these.
        rate_hourly_limit=1000,
        rate_burst_limit=1000,
        model_idle_unload_seconds=0,
    )
    for key, value in overrides.items():
        setattr(cfg, key, value)
    return cfg


@pytest.fixture()
def client(tmp_path):
    app = create_app(make_config(tmp_path))
    with TestClient(app) as test_client:
        test_client.app_ref = app  # type: ignore[attr-defined]
        yield test_client


def headers(session: str = SESSION_A) -> dict[str, str]:
    return {"X-VoxShot-Session": session}


def make_tone(path: Path, seconds: float, freq: int = 440) -> Path:
    """Generate a sine-tone WAV with ffmpeg (skips the test if unavailable)."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg not available")
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y",
            "-f", "lavfi",
            "-i", f"sine=frequency={freq}:duration={seconds}",
            "-ar", "24000", "-ac", "1",
            str(path),
        ],
        check=True,
        timeout=30,
    )
    return path


@pytest.fixture(scope="session")
def reference_wav(tmp_path_factory) -> Path:
    """6s clip: inside the 5-30s reference window."""
    return make_tone(tmp_path_factory.mktemp("audio") / "reference.wav", 6)


@pytest.fixture(scope="session")
def short_wav(tmp_path_factory) -> Path:
    """2s clip: below the reference minimum."""
    return make_tone(tmp_path_factory.mktemp("audio") / "short.wav", 2)


@pytest.fixture(scope="session")
def long_wav(tmp_path_factory) -> Path:
    """31s clip: above the reference maximum."""
    return make_tone(tmp_path_factory.mktemp("audio") / "long.wav", 31)


def wait_for_status(client: TestClient, job_id: str, session: str = SESSION_A,
                    targets=("completed", "failed"), timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        resp = client.get(f"/api/jobs/{job_id}", headers=headers(session))
        assert resp.status_code == 200, resp.text
        last = resp.json()
        if last["status"] in targets:
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} stuck at {last.get('status')}: {last}")

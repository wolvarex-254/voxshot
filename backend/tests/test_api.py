"""VoxShot API tests — fake engines, no models required."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import SESSION_A, SESSION_B, headers, make_config, wait_for_status

JOB_KEYS = {
    "id", "type", "status", "createdAt", "updatedAt", "language",
    "durationSeconds", "textPreview", "transcript", "segments",
    "fileUrl", "downloadName", "error",
}


def post_speech(client, reference_wav: Path, session=SESSION_A, **form):
    data = {"text": "Hello from VoxShot.", "language": "en", "consent": "true"}
    data.update(form)
    with reference_wav.open("rb") as fh:
        return client.post(
            "/api/speech",
            headers=headers(session),
            data=data,
            files={"reference": ("reference.wav", fh, "audio/wav")},
        )


def post_transcribe(client, audio: Path, session=SESSION_A, **form):
    data = {"language": "auto", "timestamps": "true"}
    data.update(form)
    with audio.open("rb") as fh:
        return client.post(
            "/api/transcribe",
            headers=headers(session),
            data=data,
            files={"file": ("clip.wav", fh, "audio/wav")},
        )


# -- health ------------------------------------------------------------------

def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "voxshot"
    assert body["fakeEngines"] is True
    assert body["multilingualEnabled"] is False
    assert body["speechEngine"] == "fake-speech"
    assert body["transcribeEngine"] == "fake-transcribe"
    assert body["loadedModels"] == []


# -- session header ------------------------------------------------------------

def test_missing_session_rejected(client):
    assert client.get("/api/jobs").status_code == 401
    assert client.get("/api/jobs").json()["error"]


def test_malformed_session_rejected(client):
    resp = client.get("/api/jobs", headers={"X-VoxShot-Session": "short"})
    assert resp.status_code == 400
    assert "error" in resp.json()
    resp = client.get("/api/jobs", headers={"X-VoxShot-Session": "bad session!!xxxx"})
    assert resp.status_code == 400


# -- speech lifecycle ----------------------------------------------------------

def test_speech_lifecycle_and_file_download(client, reference_wav, tmp_path):
    resp = post_speech(client, reference_wav)
    assert resp.status_code == 202, resp.text
    job = resp.json()
    assert set(job.keys()) == JOB_KEYS
    assert job["type"] == "speech"
    assert job["status"] in ("queued", "running", "completed")
    assert job["language"] == "en"
    assert job["textPreview"] == "Hello from VoxShot."
    assert job["transcript"] is None
    assert job["segments"] == []
    assert job["error"] is None

    done = wait_for_status(client, job["id"])
    assert done["status"] == "completed", done
    assert done["durationSeconds"] == 1.0
    assert done["fileUrl"] == f"/api/jobs/{job['id']}/file"
    assert done["downloadName"].endswith(".wav")

    # WAV download (default) and MP3 variant
    resp = client.get(done["fileUrl"], headers=headers())
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("audio/wav")
    assert len(resp.content) > 1000
    resp = client.get(done["fileUrl"] + "?format=mp3", headers=headers())
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("audio/mpeg")

    # Reference audio is deleted after generation completes.
    job_dir = tmp_path / "data" / "jobs" / job["id"]
    assert not (job_dir / "reference.wav").exists()
    assert not (job_dir / "upload.bin").exists()
    assert (job_dir / "output.wav").exists()


def test_speech_requires_consent(client, reference_wav):
    for consent in ("false", "", "no"):
        resp = post_speech(client, reference_wav, consent=consent)
        assert resp.status_code == 400, resp.text
        assert "onsent" in resp.json()["error"]


def test_speech_text_caps(client, reference_wav):
    resp = post_speech(client, reference_wav, text="")
    assert resp.status_code == 400
    resp = post_speech(client, reference_wav, text="x" * 501)
    assert resp.status_code == 400
    assert "500" in resp.json()["error"]
    resp = post_speech(client, reference_wav, text="x" * 500)
    assert resp.status_code == 202


def test_speech_reference_duration_caps(client, short_wav, long_wav):
    resp = post_speech(client, short_wav)
    assert resp.status_code == 400
    assert "too short" in resp.json()["error"]
    resp = post_speech(client, long_wav)
    assert resp.status_code == 400
    assert "too long" in resp.json()["error"]


def test_speech_swahili_disabled_by_default(client, reference_wav):
    resp = post_speech(client, reference_wav, language="sw")
    assert resp.status_code == 400
    assert "Swahili speech is not enabled" in resp.json()["error"]


def test_speech_invalid_language(client, reference_wav):
    resp = post_speech(client, reference_wav, language="fr")
    assert resp.status_code == 400


# -- transcribe lifecycle --------------------------------------------------------

def test_transcribe_lifecycle(client, reference_wav):
    resp = post_transcribe(client, reference_wav, language="sw", timestamps="true")
    assert resp.status_code == 202, resp.text
    job = resp.json()
    assert set(job.keys()) == JOB_KEYS
    assert job["type"] == "transcribe"
    assert job["durationSeconds"] is not None  # known from probe at creation

    done = wait_for_status(client, job["id"])
    assert done["status"] == "completed", done
    assert done["language"] == "sw"
    assert done["transcript"]
    assert done["segments"] and done["segments"][0]["text"]
    assert set(done["segments"][0].keys()) == {"start", "end", "text"}
    assert done["fileUrl"] is None  # transcript is JSON, not a file download


def test_transcribe_auto_language_and_no_timestamps(client, reference_wav):
    resp = post_transcribe(client, reference_wav, language="auto", timestamps="false")
    assert resp.status_code == 202
    done = wait_for_status(client, resp.json()["id"])
    assert done["status"] == "completed"
    assert done["language"] == "en"  # detected by (fake) engine
    assert done["segments"] == []


def test_transcribe_invalid_language(client, reference_wav):
    resp = post_transcribe(client, reference_wav, language="fr")
    assert resp.status_code == 400


# -- invalid media ---------------------------------------------------------------

def test_invalid_media_rejected(client, tmp_path):
    bogus = tmp_path / "not-audio.wav"
    bogus.write_bytes(b"this is definitely not audio" * 100)
    resp = post_speech(client, bogus)
    assert resp.status_code == 400
    assert "error" in resp.json()
    resp = post_transcribe(client, bogus)
    assert resp.status_code == 400


def test_oversized_reference_rejected(tmp_path, reference_wav):
    cfg = make_config(tmp_path, reference_max_bytes=1024)
    app = create_app(cfg)
    with TestClient(app) as client:
        resp = post_speech(client, reference_wav)
        assert resp.status_code == 413
        assert "too large" in resp.json()["error"]


# -- session isolation -------------------------------------------------------------

def test_session_isolation(client, reference_wav):
    resp = post_speech(client, reference_wav, session=SESSION_A)
    job_id = resp.json()["id"]
    wait_for_status(client, job_id, session=SESSION_A)

    # Another session: list is empty, get/file/delete all 404.
    resp = client.get("/api/jobs", headers=headers(SESSION_B))
    assert resp.status_code == 200
    assert resp.json() == {"jobs": [], "count": 0}
    assert client.get(f"/api/jobs/{job_id}", headers=headers(SESSION_B)).status_code == 404
    assert client.get(f"/api/jobs/{job_id}/file", headers=headers(SESSION_B)).status_code == 404
    assert client.delete(f"/api/jobs/{job_id}", headers=headers(SESSION_B)).status_code == 404

    # Owner still sees it.
    resp = client.get("/api/jobs", headers=headers(SESSION_A))
    assert [j["id"] for j in resp.json()["jobs"]] == [job_id]


def test_path_traversal_job_id(client):
    for bad_id in ("..%2F..%2Fetc%2Fpasswd", "..", "not-a-uuid", "a" * 36):
        resp = client.get(f"/api/jobs/{bad_id}", headers=headers())
        assert resp.status_code == 404, (bad_id, resp.text)
        assert "error" in resp.json()


# -- delete -------------------------------------------------------------------------

def test_delete_job(client, reference_wav, tmp_path):
    resp = post_transcribe(client, reference_wav)
    job_id = resp.json()["id"]
    wait_for_status(client, job_id)

    resp = client.delete(f"/api/jobs/{job_id}", headers=headers())
    assert resp.status_code == 200
    assert resp.json() == {"deleted": True, "id": job_id}
    assert client.get(f"/api/jobs/{job_id}", headers=headers()).status_code == 404
    assert not (tmp_path / "data" / "jobs" / job_id).exists()


# -- rate limiting ---------------------------------------------------------------------

def test_rate_limit(tmp_path, reference_wav):
    cfg = make_config(tmp_path, rate_hourly_limit=100, rate_burst_limit=2,
                      rate_burst_window_seconds=60)
    app = create_app(cfg)
    with TestClient(app) as client:
        assert post_transcribe(client, reference_wav).status_code == 202
        assert post_transcribe(client, reference_wav).status_code == 202
        resp = post_transcribe(client, reference_wav)
        assert resp.status_code == 429
        assert "error" in resp.json()
        assert resp.headers.get("retry-after")


# -- retention cleanup --------------------------------------------------------------------

def test_cleanup_expired_jobs(client, reference_wav, tmp_path):
    resp = post_transcribe(client, reference_wav)
    job_id = resp.json()["id"]
    wait_for_status(client, job_id)

    service = client.app_ref.state.voxshot  # type: ignore[attr-defined]
    # Backdate the job beyond the 24h retention window, then sweep.
    with service.store._lock:
        service.store._conn.execute(
            "UPDATE jobs SET created_at = '2020-01-01T00:00:00Z' WHERE id = ?",
            (job_id,),
        )
        service.store._conn.commit()
    assert service.cleanup_expired() == 1
    assert client.get(f"/api/jobs/{job_id}", headers=headers()).status_code == 404
    assert not (tmp_path / "data" / "jobs" / job_id).exists()

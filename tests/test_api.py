import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch, AsyncMock
from app.main import app
from app.models import JobStatus

client = TestClient(app)

VALID = {"is_valid":True,"reason":"ok","normalized_concept":"How does the pH scale work?","suggested_title":"pH"}
INVALID = {"is_valid":False,"reason":"Not chemistry","normalized_concept":None,"suggested_title":None}

def test_post_returns_202():
    with patch("app.main.validate_chemistry_concept", AsyncMock(return_value=VALID)):
        r = client.post("/videos", json={"concept":"How does the pH scale work?"})
    assert r.status_code==202 and "id" in r.json() and r.json()["status"]=="pending"

def test_post_invalid_422():
    with patch("app.main.validate_chemistry_concept", AsyncMock(return_value=INVALID)):
        r = client.post("/videos", json={"concept":"What is photosynthesis?"})
    assert r.status_code==422

def test_post_empty_422():
    assert client.post("/videos", json={"concept":""}).status_code==422

def test_post_too_long_422():
    assert client.post("/videos", json={"concept":"x"*301}).status_code==422

def test_post_no_body_422():
    assert client.post("/videos", json={}).status_code==422

def test_post_language_level():
    with patch("app.main.validate_chemistry_concept", AsyncMock(return_value=VALID)):
        r = client.post("/videos", json={"concept":"pH scale","language":"vi","level":"simple"})
    assert r.status_code==202
    assert r.json()["language"]=="vi" and r.json()["level"]=="simple"

def test_post_cache_hit_completed():
    with patch("app.main.validate_chemistry_concept", AsyncMock(return_value=VALID)), \
         patch("app.main.concept_cache.get", return_value="/fake/path.mp4"):
        r = client.post("/videos", json={"concept":"pH scale"})
    assert r.json()["status"]=="completed" and r.json()["download_url"] is not None

def test_get_not_found():
    assert client.get("/videos/bad-id-000").status_code==404

def test_list_is_list():
    assert isinstance(client.get("/videos").json(), list)

def test_download_pending_409():
    with patch("app.main.validate_chemistry_concept", AsyncMock(return_value=VALID)), \
         patch("app.main.run_pipeline", AsyncMock(return_value=None)):
        job_id = client.post("/videos", json={"concept":"pH scale"}).json()["id"]
    assert client.get(f"/videos/{job_id}/download").status_code==409

def test_get_has_required_fields():
    with patch("app.main.validate_chemistry_concept", AsyncMock(return_value=VALID)):
        job_id = client.post("/videos", json={"concept":"pH scale"}).json()["id"]
    d = client.get(f"/videos/{job_id}").json()
    for f in ["id","concept","status","created_at","language","level"]:
        assert f in d, f"Missing: {f}"

def test_health_structure():
    r = client.get("/health")
    assert r.status_code==200
    d = r.json()
    assert "jobs" in d and "cache" in d and "config" in d

def test_job_status_transitions():
    from app.models import VideoJob, JobStatus
    job = VideoJob(concept="test")
    assert job.status==JobStatus.PENDING
    job.update_status(JobStatus.COMPLETED)
    assert job.completed_at is not None

def test_cache_set_get(tmp_path):
    from pipeline.cache import ConceptCache
    c = ConceptCache(); f = tmp_path/"t.mp4"; f.write_bytes(b"x"*100)
    c.set("pH scale", str(f))
    assert c.get("ph scale") == str(f)

def test_cache_missing_file(tmp_path):
    from pipeline.cache import ConceptCache
    c = ConceptCache(); f = tmp_path/"gone.mp4"; f.write_bytes(b"x"); f.unlink()
    c.set("test", str(f))
    assert c.get("test") is None
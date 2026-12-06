import pytest
from fastapi.testclient import TestClient

import job_agent.api as api
from job_agent.pipeline import run_pipeline


@pytest.fixture
def client(profile, companies, session, embedder, tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    run_pipeline(
        profile,
        companies,
        sources=["greenhouse", "lever", "ashby"],
        embedder=embedder,
        session=session,
        data_dir=tmp_path,
    )
    return TestClient(api.app)


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"


def test_results_and_filters(client):
    all_jobs = client.get("/results").json()
    assert len(all_jobs) == 5
    lever = client.get("/results", params={"source": "lever"}).json()
    assert {j["source"] for j in lever} == {"lever"}
    assert client.get("/results", params={"min_match": 101}).status_code == 422
    top = all_jobs[0]
    assert {"title", "company", "match_pct", "matched_skills", "score_breakdown", "uid"} <= set(top)


def test_stats(client):
    stats = client.get("/stats").json()
    assert stats["counts"]["returned"] == 5
    assert "title:off_target" in stats["drop_reasons"]


def test_unknown_source_rejected(client):
    resp = client.post("/runs", json={"sources": ["indeed"]})
    assert resp.status_code == 422


def test_results_404_before_first_run(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    assert TestClient(api.app).get("/results").status_code == 404

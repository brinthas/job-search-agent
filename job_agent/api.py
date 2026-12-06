"""REST API around the pipeline.

python -m job_agent serve        →  http://127.0.0.1:8080/docs
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field

from . import __version__
from .config import DATA_DIR, load_companies, load_env, load_profile
from .pipeline import DEFAULT_SOURCES, run_pipeline
from .sources import ALL_SOURCES

load_env()
app = FastAPI(title="Job Search Agent", version=__version__)

_lock = threading.Lock()
_state: dict = {"running": False, "last_error": None}


def _results_path() -> Path:
    return Path(DATA_DIR) / "results.json"


def _load_results() -> dict:
    path = _results_path()
    if not path.exists():
        raise HTTPException(404, "No results yet. POST /runs first.")
    return json.loads(path.read_text())


class RunRequest(BaseModel):
    sources: list[str] = Field(default_factory=lambda: list(DEFAULT_SOURCES))
    top_n: int = Field(25, ge=1, le=200)
    min_match: int = Field(0, ge=0, le=100)
    use_llm: bool = False


def _do_run(req: RunRequest) -> None:
    try:
        run_pipeline(
            load_profile(),
            load_companies(),
            sources=req.sources,
            top_n=req.top_n,
            min_pct=req.min_match,
            use_llm=req.use_llm,
            data_dir=DATA_DIR,
        )
        _state["last_error"] = None
    except Exception as exc:  # surfaced through /runs/status
        _state["last_error"] = str(exc)
    finally:
        _state["running"] = False


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


@app.get("/profile")
def profile() -> dict:
    return load_profile()


@app.post("/runs", status_code=202)
def start_run(req: RunRequest, background: BackgroundTasks) -> dict:
    unknown = set(req.sources) - set(ALL_SOURCES)
    if unknown:
        raise HTTPException(422, f"Unknown sources: {sorted(unknown)}")
    with _lock:
        if _state["running"]:
            raise HTTPException(409, "A run is already in progress")
        _state["running"] = True
    background.add_task(_do_run, req)
    return {"message": "Run started", "sources": req.sources}


@app.get("/runs/status")
def run_status() -> dict:
    last = None
    if _results_path().exists():
        data = json.loads(_results_path().read_text())
        last = {"generated_at": data["generated_at"], "counts": data["counts"]}
    return {"running": _state["running"], "last_error": _state["last_error"], "last_run": last}


@app.get("/results")
def results(
    min_match: int = Query(0, ge=0, le=100),
    source: str | None = None,
    new_only: bool = False,
    limit: int = Query(50, ge=1, le=200),
) -> list[dict]:
    jobs = _load_results()["results"]
    if min_match:
        jobs = [j for j in jobs if j["match_pct"] >= min_match]
    if source:
        jobs = [j for j in jobs if j["source"] == source.lower()]
    if new_only:
        jobs = [j for j in jobs if j["is_new"]]
    return jobs[:limit]


@app.get("/stats")
def stats() -> dict:
    data = _load_results()
    by_source: dict[str, int] = {}
    for job in data["results"]:
        by_source[job["source"]] = by_source.get(job["source"], 0) + 1
    return {
        "generated_at": data["generated_at"],
        "embedder": data["embedder"],
        "counts": data["counts"],
        "drop_reasons": data["drop_reasons"],
        "results_by_source": by_source,
    }

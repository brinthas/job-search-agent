"""Offline test harness: a fake HTTP session that serves recorded API payloads."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from job_agent.config import load_profile
from job_agent.ranker import HashingEmbedder

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).parent.parent


def fixture(name: str):
    return json.loads((FIXTURES / name).read_text())


class FakeResponse:
    def __init__(self, status_code: int, payload=None) -> None:
        self.status_code = status_code
        self._payload = payload
        self.ok = status_code < 400

    def json(self):
        return self._payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            import requests

            raise requests.HTTPError(f"HTTP {self.status_code}")


class FakeSession:
    """Routes GET requests by URL substring. Unmatched URLs return 404."""

    def __init__(self, routes: dict[str, object]) -> None:
        self.routes = routes
        self.calls: list[tuple[str, dict | None]] = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params))
        for fragment, payload in self.routes.items():
            if fragment in url:
                if isinstance(payload, FakeResponse):
                    return payload
                return FakeResponse(200, payload)
        return FakeResponse(404, {"error": "not found"})


@pytest.fixture
def profile():
    return load_profile(ROOT / "config" / "profile.example.json")


@pytest.fixture
def companies():
    return {"greenhouse": ["acme", "ghost"], "lever": ["beta"], "ashby": ["gamma"]}


@pytest.fixture
def session():
    return FakeSession(
        {
            "boards/acme/jobs": fixture("greenhouse_acme.json"),
            "postings/beta": fixture("lever_beta.json"),
            "job-board/gamma": fixture("ashby_gamma.json"),
            "serpapi.com": fixture("serpapi_google_jobs.json"),
        }
    )


@pytest.fixture
def embedder():
    return HashingEmbedder()

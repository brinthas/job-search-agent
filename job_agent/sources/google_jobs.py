"""Google Jobs results through SerpAPI (optional).

SerpAPI is a hosted service, not open source: its free tier gives 100 searches
a month and needs SERPAPI_KEY. The key is what their servers use to
authenticate you and count your quota; the request itself runs on their side.
Without a key this source is skipped.
"""

from __future__ import annotations

import logging
import os

import requests

from ..http import make_session
from ..models import Job

logger = logging.getLogger(__name__)

URL = "https://serpapi.com/search.json"
PREFERRED_APPLY_HOSTS = ("greenhouse", "lever", "ashby", "workday", "linkedin", "naukri", "instahyre")


def build_queries(profile: dict, max_queries: int = 6) -> list[tuple[str, str]]:
    """(query, location) pairs. Google Jobs ignores site: operators, so we
    search by role and pass the place through SerpAPI's location parameter."""
    roles = profile.get("target_roles", [])
    loc_cfg = profile.get("locations", {})
    places = [f"{c}, India" for c in loc_cfg.get("cities", []) if c.lower() != "bangalore"]
    if loc_cfg.get("allow_remote"):
        places.append("India")  # "remote" is added to the query text below
    pairs: list[tuple[str, str]] = []
    for role in roles:
        for place in places:
            query = f"{role} remote" if place == "India" else role
            pairs.append((query, place))
    return pairs[:max_queries]


def _apply_url(item: dict) -> str:
    options = item.get("apply_options") or []
    for host in PREFERRED_APPLY_HOSTS:
        for opt in options:
            if host in (opt.get("link") or "").lower():
                return opt["link"]
    if options:
        return options[0].get("link", "")
    return item.get("share_link", "")


class GoogleJobsSource:
    name = "google"

    def __init__(
        self,
        profile: dict,
        api_key: str | None = None,
        session: requests.Session | None = None,
        max_queries: int = 6,
        timeout: float = 30,
    ) -> None:
        self.profile = profile
        self.api_key = api_key or os.getenv("SERPAPI_KEY", "")
        self.session = session or make_session()
        self.max_queries = max_queries
        self.timeout = timeout
        self.status: list[dict] = []

    def fetch(self) -> list[Job]:
        self.status = []
        if not self.api_key:
            logger.info("google: SERPAPI_KEY not set, skipping")
            self.status.append({"board": "serpapi", "ok": False, "jobs": 0, "error": "no_api_key"})
            return []
        jobs: list[Job] = []
        for query, location in build_queries(self.profile, self.max_queries):
            params = {
                "engine": "google_jobs",
                "q": query,
                "location": location,
                "gl": "in",
                "hl": "en",
                "api_key": self.api_key,
            }
            try:
                resp = self.session.get(URL, params=params, timeout=self.timeout)
                resp.raise_for_status()
                results = resp.json().get("jobs_results", [])
            except (requests.RequestException, ValueError) as exc:
                logger.warning("google: query '%s' failed: %s", query, exc)
                self.status.append({"board": query, "ok": False, "jobs": 0, "error": type(exc).__name__})
                continue
            for item in results:
                ext = item.get("detected_extensions") or {}
                jobs.append(
                    Job(
                        source=self.name,
                        company=item.get("company_name", ""),
                        title=item.get("title", ""),
                        location=item.get("location", ""),
                        url=_apply_url(item),
                        job_id=item.get("job_id", ""),
                        description=item.get("description", ""),
                        posted_at=ext.get("posted_at", ""),
                        salary=ext.get("salary", ""),
                    )
                )
            self.status.append({"board": query, "ok": True, "jobs": len(results), "error": ""})
        logger.info("google: %d jobs from %d queries", len(jobs), len(self.status))
        return jobs

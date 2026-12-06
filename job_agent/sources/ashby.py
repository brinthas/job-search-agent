"""Ashby public Job Posting API (no key needed).

Docs: https://developers.ashbyhq.com/docs/public-job-posting-api
"""

from __future__ import annotations

from ..models import Job
from ..text import html_to_text
from .base import BoardSource

URL = "https://api.ashbyhq.com/posting-api/job-board/{board}"


class AshbySource(BoardSource):
    name = "ashby"

    def fetch_board(self, board: str) -> list[Job]:
        data = self._get_json(URL.format(board=board), params={"includeCompensation": "true"})
        jobs = []
        for item in data.get("jobs", []):
            if item.get("isListed") is False:
                continue
            locations = [item.get("location")]
            locations += [s.get("location") for s in item.get("secondaryLocations") or []]
            location = "; ".join(loc for loc in locations if loc)
            if item.get("isRemote") and "remote" not in location.lower():
                location = f"{location} (Remote)" if location else "Remote"

            compensation = item.get("compensation") or {}
            url = item.get("jobUrl") or item.get("applyUrl", "")
            jobs.append(
                Job(
                    source=self.name,
                    company=board.replace("-", " ").title(),
                    title=(item.get("title") or "").strip(),
                    location=location,
                    url=url,
                    job_id=item.get("id") or url,
                    description=item.get("descriptionPlain") or html_to_text(item.get("descriptionHtml")),
                    department=item.get("department") or item.get("team", ""),
                    posted_at=item.get("publishedAt", ""),
                    salary=compensation.get("compensationTierSummary", "") or "",
                )
            )
        return jobs

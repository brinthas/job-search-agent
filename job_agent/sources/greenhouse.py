"""Greenhouse public Job Board API (no key needed).

Docs: https://developers.greenhouse.io/job-board.html
"""

from __future__ import annotations

from ..models import Job
from ..text import html_to_text
from .base import BoardSource

URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs"


class GreenhouseSource(BoardSource):
    name = "greenhouse"

    def fetch_board(self, board: str) -> list[Job]:
        # content=true includes the job description, which the experience
        # filter needs. Without it, every Greenhouse job looks "unspecified".
        data = self._get_json(URL.format(board=board), params={"content": "true"})
        jobs = []
        for item in data.get("jobs", []):
            location = (item.get("location") or {}).get("name", "") or ""
            offices = [o.get("name", "") for o in item.get("offices") or [] if o.get("name")]
            if offices and not location:
                location = "; ".join(offices)
            departments = item.get("departments") or []
            jobs.append(
                Job(
                    source=self.name,
                    company=item.get("company_name") or board.replace("-", " ").title(),
                    title=(item.get("title") or "").strip(),
                    location=location,
                    url=item.get("absolute_url", ""),
                    job_id=str(item.get("id", "")),
                    description=html_to_text(item.get("content")),
                    department=departments[0].get("name", "") if departments else "",
                    posted_at=item.get("first_published") or item.get("updated_at", ""),
                )
            )
        return jobs

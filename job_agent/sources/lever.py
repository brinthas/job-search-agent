"""Lever public Postings API (no key needed).

Docs: https://github.com/lever/postings-api
"""

from __future__ import annotations

from datetime import datetime, timezone

from ..models import Job
from ..text import html_to_text
from .base import BoardSource

URL = "https://api.lever.co/v0/postings/{board}"


def _ms_to_iso(value) -> str:
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return ""


class LeverSource(BoardSource):
    name = "lever"

    def fetch_board(self, board: str) -> list[Job]:
        data = self._get_json(URL.format(board=board), params={"mode": "json"})
        if not isinstance(data, list):
            raise ValueError(f"unexpected Lever payload for {board}")
        jobs = []
        for item in data:
            cats = item.get("categories") or {}
            locations = cats.get("allLocations") or ([cats["location"]] if cats.get("location") else [])
            location = "; ".join(locations)

            workplace = (item.get("workplaceType") or "").lower()
            if workplace in ("remote", "hybrid") and workplace not in location.lower():
                location = f"{location} ({workplace.title()})" if location else workplace.title()

            parts = [item.get("descriptionPlain") or html_to_text(item.get("description"))]
            for block in item.get("lists") or []:
                parts.append(block.get("text", ""))
                parts.append(html_to_text(block.get("content")))
            parts.append(item.get("additionalPlain") or "")

            jobs.append(
                Job(
                    source=self.name,
                    company=board.replace("-", " ").title(),
                    title=(item.get("text") or "").strip(),
                    location=location,
                    url=item.get("hostedUrl") or item.get("applyUrl", ""),
                    job_id=item.get("id", ""),
                    description="\n".join(p for p in parts if p),
                    department=cats.get("team") or cats.get("department", ""),
                    posted_at=_ms_to_iso(item.get("createdAt")),
                )
            )
        return jobs

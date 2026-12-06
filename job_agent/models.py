"""Core data model shared by every source, filter and ranker."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Any


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


@dataclass
class Job:
    source: str
    company: str
    title: str
    location: str
    url: str
    job_id: str = ""
    description: str = ""
    department: str = ""
    posted_at: str = ""
    salary: str = ""

    # Filled in by the pipeline
    required_years: tuple[int | None, int | None] | None = None
    location_match: str = ""
    match_score: float = 0.0
    match_pct: int = 0
    matched_skills: list[str] = field(default_factory=list)
    score_breakdown: dict[str, float] = field(default_factory=dict)
    is_new: bool = True
    llm_notes: dict[str, Any] | None = None

    @property
    def uid(self) -> str:
        """Stable identity of a posting across runs."""
        return f"{self.source}:{_norm(self.company)}:{self.job_id or self.url}"

    @property
    def dedupe_key(self) -> tuple[str, str]:
        """Same role at the same company, possibly seen via two sources."""
        return (_norm(self.company), _norm(self.title))

    @property
    def snippet(self) -> str:
        text = " ".join(self.description.split())
        return text[:300] + ("…" if len(text) > 300 else "")

    def to_dict(self, include_description: bool = False) -> dict[str, Any]:
        data = asdict(self)
        data["uid"] = self.uid
        data["snippet"] = self.snippet
        if not include_description:
            data.pop("description", None)
        return data

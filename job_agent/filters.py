"""Hard filters applied before ranking: role, seniority, experience, location.

Every function returns a reason string so a run can explain why a job was
dropped. Reasons are "prefix:detail"; the prefix is used for run statistics.
"""

from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from .models import Job
from .text import has_term, strip_terms

logger = logging.getLogger(__name__)

# ─── Experience ──────────────────────────────────────────────────────────────

_YEARS = r"(?:years?|yrs?)"
_NUM = r"(\d{1,2})"
_RANGE_RE = re.compile(rf"{_NUM}\s*\+?\s*(?:-|to)\s*{_NUM}\s*\+?\s*{_YEARS}")
_OPEN_RES = [
    re.compile(rf"{_NUM}\s*\+\s*{_YEARS}"),  # 3+ years
    re.compile(rf"{_NUM}\s+or\s+more\s+{_YEARS}"),  # 3 or more years
    # at least 3 years / minimum of 3 years
    re.compile(rf"(?:minimum(?:\s+of)?|at\s+least|min\.?)\s*{_NUM}\s*{_YEARS}"),
    re.compile(
        rf"{_NUM}\s*{_YEARS}(?:'s)?\s+(?:of\s+)?(?:[a-z/&,-]+\s+){{0,4}}?experience"
    ),  # 3 years of ML experience
]
_MAX_SANE_YEARS = 20


def extract_required_years(text: str) -> tuple[int, int | None] | None:
    """Return (min_years, max_years) required by a posting, or None.

    max_years is None for open-ended requirements such as "5+ years".
    When a posting lists several requirements, the strictest minimum wins:
    "2+ years of Docker, 5+ years overall" means 5.
    """
    if not text:
        return None
    work = text.lower().replace("–", "-").replace("—", "-")
    lows: list[int] = []
    highs: list[int] = []

    def mask(m: re.Match[str]) -> str:
        return " " * (m.end() - m.start())

    for m in _RANGE_RE.finditer(work):
        lo, hi = int(m.group(1)), int(m.group(2))
        if lo <= hi <= _MAX_SANE_YEARS:
            lows.append(lo)
            highs.append(hi)
    work = _RANGE_RE.sub(mask, work)

    for pattern in _OPEN_RES:
        for m in pattern.finditer(work):
            n = int(m.group(1))
            if 0 < n <= _MAX_SANE_YEARS:
                lows.append(n)
        work = pattern.sub(mask, work)

    if not lows:
        return None
    lo = max(lows)
    hi = max(highs) if highs else None
    if hi is not None and hi < lo:
        hi = None  # an open-ended requirement is stricter than the ranges
    return lo, hi


def check_experience(job: Job, exp_cfg: dict) -> tuple[bool, str]:
    pmin = exp_cfg.get("min_years", 0)
    upper = exp_cfg.get("max_years", 99) + exp_cfg.get("stretch_years", 0)
    req = extract_required_years(f"{job.title}\n{job.description}")
    job.required_years = req
    if req is None:
        return True, "experience:unspecified"
    lo, hi = req
    label = f"{lo}-{hi}" if hi is not None else f"{lo}+"
    if lo > upper:
        return False, f"experience:too_senior ({label} yrs)"
    if hi is not None and hi < pmin:
        return False, f"experience:too_junior ({label} yrs)"
    return True, f"experience:fits ({label} yrs)"


# ─── Location ────────────────────────────────────────────────────────────────

REMOTE_TERMS = ["remote", "fully remote", "remote first", "work from home", "wfh", "anywhere", "distributed"]
_FILLER = [
    "hybrid",
    "onsite",
    "on site",
    "in office",
    "office",
    "full time",
    "fulltime",
    "part time",
    "flexible",
    "or",
    "and",
    "in",
    "based",
    "only",
    "multiple locations",
    "locations",
    "location",
    "country",
    "time zone",
    "timezone",
    "ist",
]


def check_location(location: str, loc_cfg: dict) -> tuple[bool, str]:
    """Decide whether a posting's location fits the profile.

    Matching is whole-word, so "IN" never matches "Berlin" and "Remote - US"
    is recognised as remote restricted to another country.
    """
    keep_unknown = loc_cfg.get("keep_unknown", True)
    cities = loc_cfg.get("cities", [])
    countries = loc_cfg.get("countries", [])
    regions = loc_cfg.get("remote_regions", [])

    if not (location or "").strip():
        return keep_unknown, "location:unknown"

    for city in cities:
        if has_term(location, city):
            return True, f"location:city ({city})"

    is_remote = any(has_term(location, t) for t in REMOTE_TERMS)
    country_hit = any(has_term(location, c) for c in countries)
    region_hit = any(has_term(location, r) for r in regions)
    residual = strip_terms(location, REMOTE_TERMS + _FILLER + countries + regions)

    if is_remote:
        if not loc_cfg.get("allow_remote", True):
            return False, "location:remote_not_wanted"
        if country_hit or region_hit or not residual:
            return True, "location:remote"
        return False, f"location:remote_other_region ({residual})"

    if country_hit:
        if not residual or not loc_cfg.get("strict_cities", True):
            return True, "location:country"
        return False, f"location:other_city ({residual})"

    if not residual:
        return keep_unknown, "location:unknown"
    return False, f"location:mismatch ({residual})"


# ─── Title / role ────────────────────────────────────────────────────────────


def check_title(job: Job, profile: dict) -> tuple[bool, str]:
    title = job.title
    keywords = profile.get("title_keywords", []) + profile.get("target_roles", [])
    if keywords and not any(has_term(title, kw, allow_plural=True) for kw in keywords):
        return False, "title:off_target"
    for term in profile.get("exclude_title_terms", []):
        if has_term(title, term):
            return False, f"title:seniority ({term})"
    return True, "title:ok"


def _soft_title_term(job: Job, profile: dict) -> str | None:
    for term in profile.get("soft_title_terms", []):
        if has_term(job.title, term):
            return term
    return None


# ─── Combined ────────────────────────────────────────────────────────────────


@dataclass
class FilterReport:
    kept: list[Job] = field(default_factory=list)
    dropped: list[tuple[Job, str]] = field(default_factory=list)

    @property
    def stats(self) -> dict[str, int]:
        counts = Counter(reason.split(" ")[0] for _, reason in self.dropped)
        return {"kept": len(self.kept), "dropped": len(self.dropped), **dict(counts)}


def apply_filters(jobs: list[Job], profile: dict) -> FilterReport:
    report = FilterReport()
    exclude_kw = profile.get("exclude_keywords", [])
    for job in jobs:
        ok, reason = check_title(job, profile)
        if ok:
            ok, reason = check_location(job.location, profile.get("locations", {}))
            job.location_match = reason.split(":", 1)[1]
        if ok:
            hit = next((kw for kw in exclude_kw if has_term(job.description, kw)), None)
            if hit:
                ok, reason = False, f"keyword:excluded ({hit})"
        if ok:
            ok, reason = check_experience(job, profile.get("experience", {}))
            soft = _soft_title_term(job, profile)
            if ok and soft and reason == "experience:unspecified":
                ok, reason = False, f"title:seniority_unverified ({soft})"
        if ok:
            report.kept.append(job)
        else:
            report.dropped.append((job, reason))
    logger.info("filters: %s", report.stats)
    return report


def dedupe(jobs: list[Job]) -> list[Job]:
    """Collapse the same role at the same company seen under several
    locations or sources, keeping the first and merging locations."""
    seen: dict[tuple[str, str], Job] = {}
    for job in jobs:
        key = job.dedupe_key
        if key in seen:
            first = seen[key]
            if job.location and job.location not in first.location:
                first.location = f"{first.location}; {job.location}" if first.location else job.location
            if len(job.description) > len(first.description):
                first.description = job.description
            continue
        seen[key] = job
    return list(seen.values())

"""fetch → filter → dedupe → rank → flag new → (optional) LLM notes → save."""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import requests

from .config import DATA_DIR
from .filters import apply_filters, dedupe
from .llm import annotate_top
from .models import Job
from .ranker import Embedder, load_embedder, profile_text, rank
from .sources import BOARD_SOURCES, GoogleJobsSource

logger = logging.getLogger(__name__)

DEFAULT_SOURCES = ["greenhouse", "lever", "ashby", "google"]


@dataclass
class RunReport:
    generated_at: str
    sources: list[str]
    embedder: str
    counts: dict[str, int] = field(default_factory=dict)
    drop_reasons: dict[str, int] = field(default_factory=dict)
    source_status: dict[str, list[dict]] = field(default_factory=dict)
    results: list[Job] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["results"] = [j.to_dict() for j in self.results]
        return data


def _build_sources(names, profile, companies, session):
    built = []
    for name in names:
        if name in BOARD_SOURCES:
            boards = companies.get(name, [])
            if boards:
                built.append(BOARD_SOURCES[name](boards, session=session))
        elif name == "google":
            built.append(GoogleJobsSource(profile, session=session))
        else:
            raise ValueError(f"Unknown source '{name}'")
    return built


def run_pipeline(
    profile: dict,
    companies: dict[str, list[str]],
    sources: list[str] | None = None,
    top_n: int = 25,
    min_pct: int = 0,
    embedder: Embedder | None = None,
    use_llm: bool = False,
    session: requests.Session | None = None,
    data_dir: str | Path = DATA_DIR,
    save: bool = True,
) -> RunReport:
    sources = sources or DEFAULT_SOURCES
    data_dir = Path(data_dir)
    embedder = embedder or load_embedder()

    # 1. Fetch from every source in parallel
    source_objs = _build_sources(sources, profile, companies, session)
    with ThreadPoolExecutor(max_workers=max(len(source_objs), 1)) as pool:
        fetched = list(pool.map(lambda s: s.fetch(), source_objs))
    raw: list[Job] = [job for batch in fetched for job in batch]
    # The same posting can come back from several Google queries.
    raw = list({job.uid: job for job in raw}.values())
    status = {s.name: [st if isinstance(st, dict) else asdict(st) for st in s.status] for s in source_objs}

    # 2. Hard filters, then collapse duplicates
    report = apply_filters(raw, profile)
    unique = dedupe(report.kept)

    # 3. Rank and keep the top N
    ranked = [j for j in rank(unique, profile, embedder) if j.match_pct >= min_pct]
    top = ranked[:top_n]

    # 4. Flag postings not seen in earlier runs
    new_count = 0
    if save:
        from .store import JobStore

        new_count = JobStore(data_dir / "jobs.db").mark_and_save(top)

    # 5. Optional local-LLM fit notes
    if use_llm:
        annotate_top(top, profile_text(profile), top_n=min(10, len(top)))

    run = RunReport(
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        sources=sources,
        embedder=embedder.name,
        counts={
            "fetched": len(raw),
            "after_filters": len(report.kept),
            "after_dedupe": len(unique),
            "ranked": len(ranked),
            "returned": len(top),
            "new": new_count,
        },
        drop_reasons=report.stats,
        source_status=status,
        results=top,
    )
    if save:
        data_dir.mkdir(parents=True, exist_ok=True)
        (data_dir / "results.json").write_text(json.dumps(run.to_dict(), indent=2, default=str))
    logger.info("run complete: %s", run.counts)
    return run

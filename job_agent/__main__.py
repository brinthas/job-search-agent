"""Command line entry point.

python -m job_agent run                       # all sources, top 25
python -m job_agent run --sources greenhouse lever ashby --top 15
python -m job_agent run --llm                 # add Qwen fit notes via Ollama
python -m job_agent validate-boards           # check which company slugs exist
python -m job_agent serve --port 8080         # REST API
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import __version__
from .config import DATA_DIR, ConfigError, load_companies, load_env, load_profile
from .pipeline import DEFAULT_SOURCES, run_pipeline
from .ranker import DEFAULT_MODEL, load_embedder
from .sources import ALL_SOURCES, BOARD_SOURCES


def _print_results(run) -> None:
    c = run.counts
    print(
        f"\nFetched {c['fetched']} · kept {c['after_filters']} after filters · "
        f"{c['after_dedupe']} unique · {c['new']} new · embedder: {run.embedder}"
    )
    failed = [
        f"{name}/{st['board']} ({st['error']})"
        for name, statuses in run.source_status.items()
        for st in statuses
        if not st["ok"]
    ]
    if failed:
        print(f"Unreachable boards ({len(failed)}): {', '.join(failed[:8])}{' …' if len(failed) > 8 else ''}")
    reasons = ", ".join(f"{k}={v}" for k, v in run.drop_reasons.items() if ":" in k)
    if reasons:
        print(f"Dropped: {reasons}")
    if not run.results:
        print("\nNo matching jobs. Try widening experience.stretch_years or locations in your profile.")
        return
    print()
    for i, job in enumerate(run.results, 1):
        new = " NEW" if job.is_new else ""
        years = ""
        if job.required_years:
            lo, hi = job.required_years
            years = f" · {lo}-{hi} yrs" if hi is not None else f" · {lo}+ yrs"
        print(f"{i:>2}. [{job.match_pct:>3}%]{new} {job.title} — {job.company}")
        print(f"      {job.location or 'location n/a'}{years} · {job.source}")
        if job.matched_skills:
            print(f"      skills: {', '.join(job.matched_skills[:8])}")
        if job.llm_notes and job.llm_notes.get("fit_summary"):
            print(f"      fit: {job.llm_notes['fit_summary']}")
        print(f"      {job.url}")


def cmd_run(args) -> int:
    profile = load_profile(args.profile)
    companies = load_companies(args.companies)
    embedder = load_embedder(args.model, offline=args.offline_embedder)
    run = run_pipeline(
        profile,
        companies,
        sources=args.sources,
        top_n=args.top,
        min_pct=args.min_match,
        embedder=embedder,
        use_llm=args.llm,
    )
    _print_results(run)
    print(f"\nSaved to {Path(DATA_DIR) / 'results.json'}")
    return 0


def cmd_validate(args) -> int:
    companies = load_companies(args.companies)
    names = args.sources or list(BOARD_SOURCES)
    bad = 0
    for name in names:
        source = BOARD_SOURCES[name](companies.get(name, []))
        source.fetch()
        for st in source.status:
            mark = "ok " if st.ok else "BAD"
            detail = f"{st.jobs} jobs" if st.ok else st.error
            print(f"[{mark}] {name:<10} {st.board:<20} {detail}")
            bad += not st.ok
    print(f"\n{bad} board(s) to fix or remove in config/companies.json" if bad else "\nAll boards OK")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    uvicorn.run("job_agent.api:app", host=args.host, port=args.port, reload=False)
    return 0


def main(argv: list[str] | None = None) -> int:
    load_env()
    parser = argparse.ArgumentParser(prog="job_agent", description="Open-source job search agent")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="fetch, filter and rank jobs")
    run.add_argument("--sources", nargs="+", choices=ALL_SOURCES, default=DEFAULT_SOURCES)
    run.add_argument("--top", type=int, default=25)
    run.add_argument("--min-match", type=int, default=0, help="minimum match %% to keep")
    run.add_argument("--profile", default=None, help="path to profile JSON")
    run.add_argument("--companies", default=None, help="path to companies JSON")
    run.add_argument("--model", default=DEFAULT_MODEL, help="sentence-transformers model")
    run.add_argument("--offline-embedder", action="store_true", help="skip the model download, use hashing")
    run.add_argument("--llm", action="store_true", help="add fit notes from a local Ollama model")
    run.set_defaults(func=cmd_run)

    val = sub.add_parser("validate-boards", help="check which company board slugs exist")
    val.add_argument("--sources", nargs="+", choices=list(BOARD_SOURCES))
    val.add_argument("--companies", default=None)
    val.set_defaults(func=cmd_validate)

    srv = sub.add_parser("serve", help="start the REST API")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8080)
    srv.set_defaults(func=cmd_serve)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

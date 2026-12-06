import json

from job_agent.pipeline import run_pipeline

EXPECTED = {
    "Machine Learning Engineer",  # Acme, Bengaluru, 2-4 yrs (also on Google, deduped)
    "LLM Engineer",  # Beta, Chennai hybrid, 3+ yrs
    "Senior Machine Learning Engineer",  # Beta, Bangalore, 3-5 yrs → senior but fits
    "Applied AI Engineer",  # Gamma, Remote, 1-3 yrs
    "Data Scientist",  # Gamma, India, unspecified
}


def run(profile, companies, session, embedder, tmp_path, **kw):
    return run_pipeline(
        profile,
        companies,
        sources=["greenhouse", "lever", "ashby", "google"],
        embedder=embedder,
        session=session,
        data_dir=tmp_path,
        **kw,
    )


def test_end_to_end_keeps_only_fitting_jobs(profile, companies, session, embedder, tmp_path, monkeypatch):
    monkeypatch.setenv("SERPAPI_KEY", "test")
    report = run(profile, companies, session, embedder, tmp_path)

    titles = [j.title for j in report.results]
    assert set(titles) == EXPECTED
    assert len(titles) == len(EXPECTED), "duplicate across sources should collapse"

    # Results are sorted by score
    scores = [j.match_score for j in report.results]
    assert scores == sorted(scores, reverse=True)

    drops = report.drop_reasons
    assert drops["title:off_target"] == 2  # Account Executive, Email Marketing
    assert drops["title:seniority"] == 2  # Staff ML Engineer, ML Intern
    assert drops["location:remote_other_region"] == 1
    assert drops["location:other_city"] == 1  # Pune
    assert drops["location:mismatch"] == 1  # London
    assert drops["experience:too_senior"] == 1  # Senior AI Engineer, 5+
    assert drops["experience:too_junior"] == 1  # GenAI Developer, 0-1

    # Ghost board is reported, not fatal
    gh_status = {s["board"]: s for s in report.source_status["greenhouse"]}
    assert gh_status["ghost"]["error"] == "not_found"

    saved = json.loads((tmp_path / "results.json").read_text())
    assert saved["counts"]["returned"] == len(EXPECTED)
    assert "description" not in saved["results"][0]


def test_second_run_flags_nothing_new(profile, companies, session, embedder, tmp_path):
    first = run(profile, companies, session, embedder, tmp_path)
    assert all(j.is_new for j in first.results)
    second = run(profile, companies, session, embedder, tmp_path)
    assert second.counts["new"] == 0
    assert not any(j.is_new for j in second.results)


def test_min_match_and_top_n(profile, companies, session, embedder, tmp_path):
    report = run(profile, companies, session, embedder, tmp_path, top_n=2, min_pct=0, save=False)
    assert len(report.results) == 2
    report = run(profile, companies, session, embedder, tmp_path, min_pct=101, save=False)
    assert report.results == []

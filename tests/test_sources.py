from conftest import FakeResponse, FakeSession, fixture

from job_agent.sources import AshbySource, GoogleJobsSource, GreenhouseSource, LeverSource
from job_agent.sources.google_jobs import build_queries


def test_greenhouse_parses_and_requests_content():
    session = FakeSession({"boards/acme/jobs": fixture("greenhouse_acme.json")})
    jobs = GreenhouseSource(["acme"], session=session).fetch()
    assert len(jobs) == 6
    ml = jobs[0]
    assert ml.company == "Acme"
    assert ml.location == "Bengaluru, Karnataka, India"
    assert ml.department == "AI Platform"
    assert "2-4 years of experience" in ml.description
    assert "<" not in ml.description
    assert session.calls[0][1] == {"content": "true"}


def test_missing_board_is_reported_not_raised():
    session = FakeSession({"boards/acme/jobs": fixture("greenhouse_acme.json")})
    source = GreenhouseSource(["acme", "ghost"], session=session)
    jobs = source.fetch()
    assert len(jobs) == 6
    status = {s.board: s for s in source.status}
    assert status["ghost"].ok is False and status["ghost"].error == "not_found"


def test_server_error_does_not_stop_other_boards():
    session = FakeSession({"boards/down/jobs": FakeResponse(500), "boards/acme/jobs": fixture("greenhouse_acme.json")})
    source = GreenhouseSource(["down", "acme"], session=session)
    assert len(source.fetch()) == 6
    assert [s.ok for s in source.status] == [False, True]


def test_lever_includes_lists_and_workplace():
    jobs = LeverSource(["beta"], session=FakeSession({"postings/beta": fixture("lever_beta.json")})).fetch()
    llm = jobs[0]
    assert llm.title == "LLM Engineer"
    assert llm.location == "Chennai (Hybrid)"
    assert "3+ years of experience" in llm.description
    assert llm.posted_at.startswith("2025-12-01")


def test_ashby_skips_unlisted_and_marks_remote():
    jobs = AshbySource(["gamma"], session=FakeSession({"job-board/gamma": fixture("ashby_gamma.json")})).fetch()
    assert [j.title for j in jobs] == ["Applied AI Engineer", "Machine Learning Engineer", "Data Scientist"]
    assert jobs[0].location == "Remote"
    assert jobs[0].salary == "₹25L – ₹35L"


def test_google_skips_without_key(profile):
    source = GoogleJobsSource(profile, api_key="", session=FakeSession({}))
    assert source.fetch() == []
    assert source.status[0]["error"] == "no_api_key"


def test_google_parses_and_prefers_ats_link(profile):
    session = FakeSession({"serpapi.com": fixture("serpapi_google_jobs.json")})
    jobs = GoogleJobsSource(profile, api_key="k", session=session, max_queries=1).fetch()
    assert len(jobs) == 2
    assert jobs[0].url == "https://boards.greenhouse.io/acme/jobs/1001"
    assert session.calls[0][1]["gl"] == "in"


def test_google_queries_cover_cities_and_remote(profile):
    pairs = build_queries(profile, max_queries=100)
    places = {place for _, place in pairs}
    assert {"Chennai, India", "Bengaluru, India", "Hyderabad, India", "India"} <= places
    assert all("site:" not in q for q, _ in pairs)

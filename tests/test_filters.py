import pytest

from job_agent.filters import (
    apply_filters,
    check_experience,
    check_location,
    check_title,
    dedupe,
    extract_required_years,
)
from job_agent.models import Job
from job_agent.text import has_term, html_to_text


def make_job(title="AI Engineer", location="Chennai", description="", company="Acme", source="test"):
    return Job(
        source=source,
        company=company,
        title=title,
        location=location,
        url=f"https://x/{title}",
        description=description,
    )


# ─── text helpers ────────────────────────────────────────────────────────────


def test_html_to_text_handles_escaped_html():
    raw = "&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;/ul&gt;"
    assert html_to_text(raw) == "Hello & welcome\nPython"


@pytest.mark.parametrize(
    "text,term,expected",
    [
        ("Senior HTML Developer", "ml", False),
        ("Email Marketing", "ai", False),
        ("Maintenance Lead", "ai", False),
        ("AI/ML Engineer", "ml", True),
        ("Gen-AI Engineer", "ai", True),
        ("Berlin, Germany", "in", False),
    ],
)
def test_has_term_is_whole_word(text, term, expected):
    assert has_term(text, term) is expected


# ─── experience ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text,expected",
    [
        ("We need 2-4 years of experience", (2, 4)),
        ("2 to 3 yrs in ML", (2, 3)),
        ("3–5 years experience", (3, 5)),
        ("5+ years of experience", (5, None)),
        ("at least 4 years", (4, None)),
        ("minimum of 2 years", (2, None)),
        ("3 years of hands-on industry experience", (3, None)),
        ("2+ years with Docker and 5+ years overall", (5, None)),
        ("1-3 years experience; 2+ years Python", (2, 3)),
        ("No requirement stated", None),
        ("Founded 25 years ago", None),
    ],
)
def test_extract_required_years(text, expected):
    assert extract_required_years(text) == expected


EXP = {"min_years": 2, "max_years": 3, "stretch_years": 0}


@pytest.mark.parametrize(
    "description,ok,reason_prefix",
    [
        ("2-4 years of experience", True, "experience:fits"),
        ("3+ years of experience", True, "experience:fits"),
        ("4+ years of experience", False, "experience:too_senior"),
        ("0-1 years of experience", False, "experience:too_junior"),
        ("Nothing about years", True, "experience:unspecified"),
    ],
)
def test_check_experience(description, ok, reason_prefix):
    result, reason = check_experience(make_job(description=description), EXP)
    assert result is ok
    assert reason.startswith(reason_prefix)


def test_stretch_years_widens_the_window():
    job = make_job(description="4+ years of experience")
    assert check_experience(job, {**EXP, "stretch_years": 1})[0] is True


# ─── location ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "location,ok,kind",
    [
        ("Chennai, Tamil Nadu, India", True, "city"),
        ("Bangalore", True, "city"),
        ("Hyderabad; San Francisco", True, "city"),
        ("Remote", True, "remote"),
        ("Remote - India", True, "remote"),
        ("Anywhere", True, "remote"),
        ("Remote - APAC", True, "remote"),
        ("Remote - US", False, "remote_other_region"),
        ("Remote, Europe", False, "remote_other_region"),
        ("India", True, "country"),
        ("Pune, India", False, "other_city"),
        ("Berlin, Germany", False, "mismatch"),
        ("New York, NY", False, "mismatch"),
        ("Singapore", False, "mismatch"),
        ("", True, "unknown"),
        ("Hybrid", True, "unknown"),
    ],
)
def test_check_location(profile, location, ok, kind):
    result, reason = check_location(location, profile["locations"])
    assert result is ok, reason
    assert reason.split(":", 1)[1].startswith(kind)


def test_remote_can_be_switched_off(profile):
    cfg = {**profile["locations"], "allow_remote": False}
    assert check_location("Remote", cfg)[0] is False


def test_non_strict_cities_accepts_any_indian_city(profile):
    cfg = {**profile["locations"], "strict_cities": False}
    assert check_location("Pune, India", cfg)[0] is True


# ─── title ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "title,ok",
    [
        ("Machine Learning Engineer", True),
        ("GenAI Developer", True),
        ("Data Scientist II", True),
        ("Account Executive", False),
        ("HTML Developer", False),
        ("Staff ML Engineer", False),
        ("AI Engineering Manager", False),
        ("ML Intern", False),
    ],
)
def test_check_title(profile, title, ok):
    assert check_title(make_job(title=title), profile)[0] is ok


def test_senior_kept_only_when_experience_fits(profile):
    jobs = [
        make_job("Senior ML Engineer", description="3-5 years of experience"),
        make_job("Senior AI Engineer", description="Great team"),
        make_job("Senior Data Scientist", description="6+ years of experience"),
    ]
    report = apply_filters(jobs, profile)
    assert [j.title for j in report.kept] == ["Senior ML Engineer"]
    reasons = dict((j.title, r) for j, r in report.dropped)
    assert reasons["Senior AI Engineer"].startswith("title:seniority_unverified")
    assert reasons["Senior Data Scientist"].startswith("experience:too_senior")


def test_dedupe_merges_locations_across_sources():
    a = make_job("ML Engineer", "Chennai", source="greenhouse")
    b = make_job("ML Engineer", "Bengaluru", source="google", description="longer description here")
    c = make_job("Data Scientist", "Chennai")
    out = dedupe([a, b, c])
    assert len(out) == 2
    assert out[0].location == "Chennai; Bengaluru"
    assert out[0].description == "longer description here"

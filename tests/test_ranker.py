from job_agent.models import Job
from job_agent.ranker import WEIGHTS, rank, skill_matches, title_score


def job(title, description, location_match="city (Chennai)"):
    j = Job(source="t", company="C", title=title, location="Chennai", url=f"u/{title}", description=description)
    j.location_match = location_match
    return j


def test_relevant_job_outranks_generic_one(profile, embedder):
    strong = job(
        "Machine Learning Engineer",
        "Python, LangChain, RAG, FAISS, ChromaDB, vLLM, FastAPI, Docker, AWS Bedrock",
    )
    weak = job("Data Scientist", "Excel dashboards and stakeholder reporting")
    ranked = rank([weak, strong], profile, embedder)
    assert ranked[0] is strong
    assert ranked[0].match_pct > ranked[1].match_pct


def test_score_is_weighted_sum_of_breakdown(profile, embedder):
    (j,) = rank([job("AI Engineer", "Python and RAG")], profile, embedder)
    assert set(j.score_breakdown) == set(WEIGHTS)
    expected = sum(WEIGHTS[k] * v for k, v in j.score_breakdown.items())
    assert abs(j.match_score - round(expected, 4)) < 1e-6
    assert 0 <= j.match_pct <= 100


def test_exploring_skills_count_half(profile):
    core, core_score = skill_matches(job("x", "Python"), profile)
    exp, exp_score = skill_matches(job("x", "Snowflake"), profile)
    assert core == ["Python"]
    assert exp == ["Snowflake (exploring)"]
    assert exp_score == core_score / 2


def test_title_score(profile):
    assert title_score(job("Senior Machine Learning Engineer", ""), profile) == 1.0
    assert title_score(job("ML Platform Engineer", ""), profile) == 1.0  # contains "ML Engineer"
    assert 0 < title_score(job("Machine Learning Researcher", ""), profile) < 1.0
    assert title_score(job("Accountant", ""), profile) == 0.0


def test_location_preference_breaks_ties(profile, embedder):
    a = job("AI Engineer", "Python", location_match="city (Chennai)")
    b = job("AI Engineer ", "Python", location_match="unknown")
    ranked = rank([b, a], profile, embedder)
    assert ranked[0] is a

# Job Search Agent

An open-source agent that pulls AI/ML job postings from public company job boards, drops the ones that don't fit your experience level and location, and ranks the rest against your skills with a local embedding model.

No paid APIs are required. Greenhouse, Lever and Ashby expose public job-board APIs; ranking runs on `BAAI/bge-small-en-v1.5` on your CPU; optional fit notes come from Qwen3-4B through Ollama on your own machine.

```
config/profile.json ─┐
config/companies.json┤
                     ▼
   ┌───────────── fetch (parallel) ─────────────┐
   │ Greenhouse   Lever   Ashby   Google Jobs*  │
   └────────────────────┬───────────────────────┘
                        ▼
   hard filters: role · seniority · location · years of experience
                        ▼
   dedupe across sources and locations
                        ▼
   rank: 0.50 semantic (bge-small) + 0.25 skills + 0.15 title + 0.10 location
                        ▼
   SQLite history → flags NEW postings since last run
                        ▼
   optional: Qwen3-4B (Ollama) fit summary, strengths, gaps
                        ▼
   data/results.json · CLI table · FastAPI
```
\* Google Jobs goes through SerpAPI's free tier and is skipped when no key is set.

## Quick start

```bash
git clone https://github.com/brinthas/job-search-agent.git
cd job-search-agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp config/profile.example.json config/profile.json      # then edit it
python -m job_agent validate-boards                     # prune company slugs that 404
python -m job_agent run --top 20
```

Sample output from the recorded fixtures in `tests/fixtures`, ranked with the offline embedder:

```
Fetched 15 · kept 6 after filters · 5 unique · 5 new · embedder: hashing-fallback
Dropped: title:off_target=2, title:seniority=2, location:remote_other_region=1, location:other_city=1,
         location:mismatch=1, experience:too_senior=1, experience:too_junior=1

 1. [ 63%] NEW Machine Learning Engineer — Acme
      Bengaluru, Karnataka, India · 2-4 yrs · greenhouse
      skills: Python, FastAPI, Docker, LangChain, RAG, FAISS, Embeddings, AWS
      https://boards.greenhouse.io/acme/jobs/1001
 2. [ 54%] NEW LLM Engineer — Beta
      Chennai (Hybrid) · 3+ yrs · lever
      skills: Python, LangGraph, LLM, vLLM, Ollama, ChromaDB, Vector Database
```

## Commands

| Command | What it does |
|---|---|
| `python -m job_agent run` | Fetch from all sources, filter, rank, save `data/results.json` |
| `run --sources greenhouse lever ashby` | Keyless sources only |
| `run --top 15 --min-match 50` | Limit and threshold the output |
| `run --llm` | Add fit notes from a local Ollama model (`ollama pull qwen3:4b`) |
| `run --offline-embedder` | Skip the model download and rank with keyword hashing |
| `python -m job_agent validate-boards` | Report which company slugs exist on each ATS |
| `python -m job_agent serve` | REST API on http://127.0.0.1:8080/docs |

### REST API

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | |
| GET | `/profile` | The profile used for matching |
| POST | `/runs` | Starts a run in the background. Body: `{"sources": [...], "top_n": 25, "min_match": 0, "use_llm": false}` |
| GET | `/runs/status` | Running flag, last error, last run's counts |
| GET | `/results?min_match=60&source=lever&new_only=true&limit=20` | Ranked results |
| GET | `/stats` | Counts, drop reasons, results per source |

## Configuring your profile

`config/profile.json` is git-ignored so your personal details stay local. The fields that drive filtering:

```jsonc
"experience": { "min_years": 2, "max_years": 3, "stretch_years": 0 },
"locations": {
  "cities": ["Chennai", "Bengaluru", "Bangalore", "Hyderabad"],
  "countries": ["India"],
  "allow_remote": true,
  "remote_regions": ["India", "APAC", "Asia", "Anywhere", "Worldwide", "Global"],
  "strict_cities": true,      // drop onsite roles in other Indian cities
  "keep_unknown": true        // keep postings with no usable location
},
"exclude_title_terms": ["staff", "principal", "lead", "manager", "intern", ...],
"soft_title_terms": ["senior", "sr"]
```

How the filters decide:

- **Experience.** The description is scanned for requirements such as `2-4 years`, `3+ yrs`, `at least 2 years`, `3 years of ML experience`. If a posting lists several, the strictest minimum wins (`2+ years Docker, 5+ years overall` → 5). A posting passes when its range overlaps `[min_years, max_years + stretch_years]`. Postings that state nothing are kept.
- **Location.** Whole-word matching against your cities and countries. `Remote` and `Remote - India` pass; `Remote - US` doesn't; `Pune, India` is dropped when `strict_cities` is on.
- **Title.** The title has to contain one of `title_keywords` or `target_roles` as a whole word (so `ml` never matches `HTML` and `ai` never matches `Email`). Hard seniority terms drop the job; "Senior" is kept only when the description states an experience range that fits yours.
- **Skills.** `skills` are what you've used in production; `exploring_skills` count half in the score and are labelled `(exploring)` in results.

Each dropped job carries a reason, and every run reports the counts, so you can see exactly why something didn't make the list.

## Adding companies

Edit `config/companies.json`. The slug is the last part of the company's job-board URL:

| ATS | Board URL | Slug |
|---|---|---|
| Greenhouse | `boards.greenhouse.io/databricks` | `databricks` |
| Lever | `jobs.lever.co/palantir` | `palantir` |
| Ashby | `jobs.ashbyhq.com/openai` | `openai` |

The included list is a starting point; companies move between ATS vendors, so run `validate-boards` and remove anything that reports `not_found`.

## Running it daily

```bash
# crontab -e  → every day at 08:15 IST
15 8 * * * cd /path/to/job-search-agent && .venv/bin/python -m job_agent run --top 20 >> data/cron.log 2>&1
```
The SQLite history in `data/jobs.db` marks postings you haven't seen before as `NEW`, and `GET /results?new_only=true` returns only those.

## Why not LinkedIn or Indeed?

Both prohibit automated scraping in their terms and actively block it, so this project doesn't include scrapers for them. Most roles on those sites are also posted on the company's own ATS board, which is what this agent reads. Google Jobs (via SerpAPI) covers aggregator listings when you want wider reach.

## Development

```bash
pip install -e ".[dev]"
pytest -q          # offline: every source is tested against recorded API payloads
ruff check . && ruff format --check .
```

```
job_agent/
├── sources/        greenhouse.py · lever.py · ashby.py · google_jobs.py · base.py
├── filters.py      title, seniority, location and experience rules + dedupe
├── ranker.py       pluggable embedder (bge-small / hashing fallback) and scoring
├── pipeline.py     orchestration and run report
├── store.py        SQLite history for NEW flags
├── llm.py          optional Ollama fit notes
├── api.py          FastAPI app
└── __main__.py     CLI
```

## License

MIT

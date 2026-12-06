"""Optional fit notes from a local open-source LLM served by Ollama.

Default model: qwen3:4b (`ollama pull qwen3:4b`). Nothing leaves your machine.
If Ollama isn't running, the step is skipped and the run still succeeds.
"""

from __future__ import annotations

import json
import logging
import os

import requests

from .models import Job

logger = logging.getLogger(__name__)

PROMPT = """You are helping a candidate triage job postings. Be concise and factual.

Candidate profile:
{profile}

Job posting:
Title: {title}
Company: {company}
Location: {location}
Description (truncated):
{description}

Return JSON with exactly these keys:
"fit_summary": one sentence on why this role fits or doesn't,
"strengths": up to 3 candidate skills this role values,
"gaps": up to 3 requirements the candidate doesn't clearly meet,
"required_years": the minimum years of experience the posting asks for, or null.
"""


class OllamaClient:
    def __init__(self, base_url: str | None = None, model: str | None = None, timeout: float = 120) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")
        self.model = model or os.getenv("OLLAMA_MODEL", "qwen3:4b")
        self.timeout = timeout

    def available(self) -> bool:
        try:
            return requests.get(f"{self.base_url}/api/tags", timeout=3).ok
        except requests.RequestException:
            return False

    def annotate(self, job: Job, profile_summary: str) -> dict | None:
        payload = {
            "model": self.model,
            "prompt": PROMPT.format(
                profile=profile_summary,
                title=job.title,
                company=job.company,
                location=job.location,
                description=job.description[:3000],
            ),
            "format": "json",
            "stream": False,
            "think": False,  # skip Qwen3's reasoning trace; we only want the JSON
            "options": {"temperature": 0.1},
        }
        try:
            resp = requests.post(f"{self.base_url}/api/generate", json=payload, timeout=self.timeout)
            resp.raise_for_status()
            return json.loads(resp.json().get("response", "{}"))
        except (requests.RequestException, ValueError) as exc:
            logger.warning("ollama: failed on '%s': %s", job.title, exc)
            return None


def annotate_top(jobs: list[Job], profile_summary: str, top_n: int = 10, client: OllamaClient | None = None) -> int:
    client = client or OllamaClient()
    if not client.available():
        logger.warning("ollama: not reachable at %s, skipping fit notes", client.base_url)
        return 0
    done = 0
    for job in jobs[:top_n]:
        notes = client.annotate(job, profile_summary)
        if notes:
            job.llm_notes = notes
            done += 1
    logger.info("ollama: annotated %d jobs with %s", done, client.model)
    return done

"""Ranking jobs against the profile.

final = 0.50 * semantic   (cosine similarity, BAAI/bge-small-en-v1.5)
      + 0.25 * skills     (share of your skills named in the posting)
      + 0.15 * title      (posting title matches one of your target roles)
      + 0.10 * location   (preferred city > remote > country > unknown)

The embedder is pluggable. SentenceTransformerEmbedder is the real model;
HashingEmbedder is a dependency-free fallback used in tests and when the model
can't be downloaded, so the pipeline always runs.
"""

from __future__ import annotations

import hashlib
import logging
import re
from typing import Protocol

import numpy as np

from .models import Job
from .text import has_term, normalize

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
# bge models expect this prefix on the query side of a retrieval pair.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

WEIGHTS = {"semantic": 0.50, "skills": 0.25, "title": 0.15, "location": 0.10}
LOCATION_SCORES = {"city": 1.0, "remote": 0.8, "country": 0.5, "unknown": 0.2}


class Embedder(Protocol):
    name: str

    def encode(self, texts: list[str], is_query: bool = False) -> np.ndarray:
        """Return L2-normalised vectors, one row per text."""


class SentenceTransformerEmbedder:
    def __init__(self, model_name: str = DEFAULT_MODEL, device: str | None = None) -> None:
        from sentence_transformers import SentenceTransformer  # optional dependency

        self.name = model_name
        self.model = SentenceTransformer(model_name, device=device)

    def encode(self, texts: list[str], is_query: bool = False) -> np.ndarray:
        if is_query and "bge" in self.name.lower():
            texts = [BGE_QUERY_PREFIX + t for t in texts]
        return np.asarray(self.model.encode(texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False))


class HashingEmbedder:
    """Bag-of-words feature hashing. Crude, but deterministic and offline."""

    name = "hashing-fallback"

    def __init__(self, dim: int = 2048) -> None:
        self.dim = dim

    def encode(self, texts: list[str], is_query: bool = False) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for row, text in enumerate(texts):
            tokens = re.findall(r"[a-z0-9+#]+", text.lower())
            for tok in tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:], strict=False)]:
                idx = int(hashlib.md5(tok.encode()).hexdigest(), 16) % self.dim
                out[row, idx] += 1.0
            norm = np.linalg.norm(out[row])
            if norm:
                out[row] /= norm
        return out


def load_embedder(model_name: str = DEFAULT_MODEL, offline: bool = False) -> Embedder:
    if offline:
        return HashingEmbedder()
    try:
        return SentenceTransformerEmbedder(model_name)
    except Exception as exc:  # ImportError, download failure, CUDA issues...
        logger.warning("Could not load %s (%s); falling back to hashing embedder", model_name, exc)
        return HashingEmbedder()


def profile_text(profile: dict) -> str:
    return " | ".join(
        [
            f"{profile.get('title', '')} with {profile.get('years_experience', '')} years of experience",
            "Target roles: " + ", ".join(profile.get("target_roles", [])),
            "Skills: " + ", ".join(profile.get("skills", [])),
            "Experience: " + ". ".join(profile.get("experience_highlights", [])),
        ]
    )


def job_text(job: Job, max_chars: int = 2000) -> str:
    return f"{job.title}. {job.department}. {job.description[:max_chars]}"


def skill_matches(job: Job, profile: dict) -> tuple[list[str], float]:
    """Skills named in the posting, and a 0-1 coverage score.
    Exploring-only skills count half, so the score reflects production depth."""
    text = f"{job.title}\n{job.description}"
    core = [s for s in profile.get("skills", []) if has_term(text, s, allow_plural=True)]
    exploring = [s for s in profile.get("exploring_skills", []) if has_term(text, s, allow_plural=True)]
    # Saturate at 10 matched skills: nobody's posting lists all 30 of yours.
    score = min((len(core) + 0.5 * len(exploring)) / 10.0, 1.0)
    return core + [f"{s} (exploring)" for s in exploring], score


def title_score(job: Job, profile: dict) -> float:
    title_tokens = set(normalize(job.title).split())
    best = 0.0
    for role in profile.get("target_roles", []):
        role_tokens = set(normalize(role).split())
        if role_tokens and role_tokens <= title_tokens:
            return 1.0
        if role_tokens:
            best = max(best, len(role_tokens & title_tokens) / len(role_tokens))
    return best


def rank(jobs: list[Job], profile: dict, embedder: Embedder) -> list[Job]:
    if not jobs:
        return []
    profile_vec = embedder.encode([profile_text(profile)], is_query=True)[0]
    job_vecs = embedder.encode([job_text(j) for j in jobs])
    semantic = np.clip(job_vecs @ profile_vec, 0.0, 1.0)

    for job, sem in zip(jobs, semantic, strict=True):
        matched, skills = skill_matches(job, profile)
        loc_kind = job.location_match.split(" ")[0] if job.location_match else "unknown"
        parts = {
            "semantic": round(float(sem), 4),
            "skills": round(skills, 4),
            "title": round(title_score(job, profile), 4),
            "location": LOCATION_SCORES.get(loc_kind, 0.2),
        }
        job.score_breakdown = parts
        job.matched_skills = matched
        job.match_score = round(sum(WEIGHTS[k] * v for k, v in parts.items()), 4)
        job.match_pct = round(job.match_score * 100)

    jobs.sort(key=lambda j: j.match_score, reverse=True)
    return jobs

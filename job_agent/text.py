"""Small text helpers: HTML cleanup and whole-word matching."""

from __future__ import annotations

import html
import re
from functools import lru_cache

_BLOCK_TAGS = re.compile(r"(?i)<\s*(br|/p|/li|/div|/h[1-6]|/tr)\s*/?\s*>")
_ANY_TAG = re.compile(r"<[^>]+>")


def html_to_text(raw: str | None) -> str:
    """Convert (possibly entity-escaped) HTML to plain text.

    Greenhouse returns job content HTML-escaped ("&lt;p&gt;"), so we unescape
    once before stripping tags and once after to resolve inner entities.
    """
    if not raw:
        return ""
    text = html.unescape(raw)
    text = _BLOCK_TAGS.sub("\n", text)
    text = _ANY_TAG.sub(" ", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t\r\f\v ]+", " ", text)
    lines = (line.strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def normalize(text: str | None) -> str:
    """Lowercase and turn punctuation into single spaces."""
    return re.sub(r"[^a-z0-9+#]+", " ", (text or "").lower()).strip()


@lru_cache(maxsize=4096)
def _term_pattern(term: str, allow_plural: bool) -> re.Pattern[str]:
    escaped = re.escape(normalize(term))
    plural = "s?" if allow_plural else ""
    # Treat only letters/digits as word characters, so "ml" won't match "html"
    # and "ai" won't match "email" or "maintenance".
    return re.compile(rf"(?<![a-z0-9]){escaped}{plural}(?![a-z0-9])")


def has_term(text: str, term: str, allow_plural: bool = False) -> bool:
    """Whole-word, case-insensitive match on normalized text."""
    if not term.strip():
        return False
    return bool(_term_pattern(term, allow_plural).search(normalize(text)))


def strip_terms(text: str, terms: list[str]) -> str:
    """Remove every whole-word occurrence of the given terms."""
    result = normalize(text)
    # Longest first so "work from home" goes before "home".
    for term in sorted(terms, key=len, reverse=True):
        result = _term_pattern(term, False).sub(" ", result)
    return " ".join(result.split())

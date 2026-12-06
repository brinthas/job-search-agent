"""Loading the candidate profile and the list of company job boards."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = Path(os.getenv("JOB_AGENT_DATA_DIR", ROOT / "data"))

PROFILE_PATH = CONFIG_DIR / "profile.json"
PROFILE_EXAMPLE_PATH = CONFIG_DIR / "profile.example.json"
COMPANIES_PATH = CONFIG_DIR / "companies.json"

REQUIRED_PROFILE_KEYS = ("title", "target_roles", "skills", "experience", "locations")


class ConfigError(ValueError):
    pass


def load_env(path: Path = ROOT / ".env") -> None:
    """Minimal .env loader so python-dotenv isn't a hard dependency."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_profile(path: str | Path | None = None) -> dict[str, Any]:
    if path is None:
        path = PROFILE_PATH if PROFILE_PATH.exists() else PROFILE_EXAMPLE_PATH
        if path == PROFILE_EXAMPLE_PATH:
            logger.warning(
                "config/profile.json not found, using profile.example.json. Copy it to config/profile.json and edit it."
            )
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Profile not found: {path}")
    profile = json.loads(path.read_text())
    missing = [k for k in REQUIRED_PROFILE_KEYS if k not in profile]
    if missing:
        raise ConfigError(f"Profile {path} is missing keys: {', '.join(missing)}")
    return profile


def load_companies(path: str | Path | None = None) -> dict[str, list[str]]:
    path = Path(path or COMPANIES_PATH)
    if not path.exists():
        raise ConfigError(f"Company list not found: {path}")
    raw = json.loads(path.read_text())
    return {k: list(v) for k, v in raw.items() if not k.startswith("_")}

"""Job sources. Board sources read public ATS APIs; Google Jobs is optional."""

from __future__ import annotations

from .ashby import AshbySource
from .base import BoardSource, BoardStatus
from .google_jobs import GoogleJobsSource
from .greenhouse import GreenhouseSource
from .lever import LeverSource

BOARD_SOURCES: dict[str, type[BoardSource]] = {
    "greenhouse": GreenhouseSource,
    "lever": LeverSource,
    "ashby": AshbySource,
}

ALL_SOURCES = [*BOARD_SOURCES, "google"]

__all__ = [
    "ALL_SOURCES",
    "BOARD_SOURCES",
    "AshbySource",
    "BoardSource",
    "BoardStatus",
    "GoogleJobsSource",
    "GreenhouseSource",
    "LeverSource",
]

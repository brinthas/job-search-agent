"""Base class for sources that read one public job board per company."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests

from ..http import make_session
from ..models import Job

logger = logging.getLogger(__name__)


class BoardNotFound(Exception):
    pass


@dataclass
class BoardStatus:
    board: str
    ok: bool
    jobs: int = 0
    error: str = ""


class BoardSource:
    """Fetches every configured board concurrently; one bad board never stops the run."""

    name = "base"

    def __init__(
        self,
        boards: list[str],
        session: requests.Session | None = None,
        timeout: float = 20,
        max_workers: int = 8,
    ) -> None:
        self.boards = boards
        self.session = session or make_session()
        self.timeout = timeout
        self.max_workers = max_workers
        self.status: list[BoardStatus] = []

    # Subclasses implement this.
    def fetch_board(self, board: str) -> list[Job]:  # pragma: no cover
        raise NotImplementedError

    def _get_json(self, url: str, params: dict | None = None):
        resp = self.session.get(url, params=params, timeout=self.timeout)
        if resp.status_code == 404:
            raise BoardNotFound(url)
        resp.raise_for_status()
        return resp.json()

    def _safe_fetch(self, board: str) -> tuple[BoardStatus, list[Job]]:
        try:
            jobs = self.fetch_board(board)
            return BoardStatus(board, True, len(jobs)), jobs
        except BoardNotFound:
            logger.info("%s: board '%s' not found", self.name, board)
            return BoardStatus(board, False, error="not_found"), []
        except (requests.RequestException, ValueError) as exc:
            logger.warning("%s: board '%s' failed: %s", self.name, board, exc)
            return BoardStatus(board, False, error=type(exc).__name__), []

    def fetch(self) -> list[Job]:
        self.status = []
        jobs: list[Job] = []
        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            for status, board_jobs in pool.map(self._safe_fetch, self.boards):
                self.status.append(status)
                jobs.extend(board_jobs)
        ok = sum(s.ok for s in self.status)
        logger.info("%s: %d jobs from %d/%d boards", self.name, len(jobs), ok, len(self.boards))
        return jobs

"""Shared application singletons.

One Repository for the process. Cloud Run is configured single-instance
(see docs/decisions.md), so a process-local SQLite file is the whole
persistence story for now.
"""

from __future__ import annotations

import config
from persistence.repository import Repository
from persistence.seed_aurora import seed

_repo: Repository | None = None


def get_repo() -> Repository:
    global _repo
    if _repo is None:
        _repo = Repository(config.DB_PATH)
    return _repo


def bootstrap() -> None:
    """Create the schema and seed Project Aurora if absent. Idempotent, so
    it is safe on every boot."""
    seed(get_repo())

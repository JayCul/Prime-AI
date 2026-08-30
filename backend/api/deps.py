"""Shared application singletons.

One Repository for the process.

Which backend it uses is decided here and nowhere else: a Postgres DSN if
DATABASE_URL is set, a local SQLite file otherwise. Development therefore
needs no database server, and deployment needs no persistent disk - a
container's filesystem is ephemeral, so a SQLite file written beside the
code is erased by every restart, taking uploaded screenplays and finished
analyses with it.
"""

from __future__ import annotations

import config
from persistence.repository import Repository
from persistence.seed_aurora import seed

_repo: Repository | None = None


def get_repo() -> Repository:
    global _repo
    if _repo is None:
        if config.DATABASE_URL:
            _repo = Repository(dsn=config.DATABASE_URL)
        else:
            _repo = Repository(db_path=config.DB_PATH)
    return _repo


def bootstrap() -> None:
    """Create the schema and seed Project Aurora if absent. Idempotent, so
    it is safe on every boot."""
    seed(get_repo())

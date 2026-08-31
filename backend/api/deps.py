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
    _fail_runs_orphaned_by_a_restart()


def _fail_runs_orphaned_by_a_restart() -> None:
    """Closes out analyses that were in flight when the process died.

    The runner tracks "is something running" in memory, so a crash or a
    restart loses that flag while the database keeps a row saying RUNNING
    for ever. Observed on Render: the container died the moment an
    analysis began, and the run sat at status=running with an empty error
    and no agents, which says nothing about what happened.

    Nothing can still be running at the instant we boot, so anything
    marked RUNNING is by definition orphaned. Recording that with an
    explicit reason turns a silent hang into a visible failure, and gives
    the next crash somewhere to leave evidence.
    """
    from domain.enums import TaskStatus
    from domain.models import AnalysisRun
    from persistence import repository as repo_mod

    repo = get_repo()
    for run in repo.list(repo_mod.RUNS, AnalysisRun):
        if run.status != TaskStatus.RUNNING:
            continue
        run.status = TaskStatus.FAILED
        run.error = (
            "The server restarted while this analysis was running, so it was "
            "lost. This is not a failure of the agents: nothing they had "
            "produced was recorded. Start a new analysis."
        )
        run.finished_at = _utcnow()
        repo.put(repo_mod.RUNS, run)


def _utcnow():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)

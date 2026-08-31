"""Which film the studio is currently working on.

Prime AI was built single-project: one row with a fixed id, and every
upload overwrote it and deleted the previous film's scenes, characters,
locations, budget and schedule. Analysing a second screenplay therefore
destroyed the first, and there was nothing to look back at.

The storage layer never had that limitation - every row is already keyed
by `project_id` - so the fix is to stop hardcoding which project the
application is pointed at. That is what this module holds.

The selection is persisted rather than kept in memory so it survives a
restart, and every lookup falls back to the seeded demo, so a fresh
database and a corrupted selection both behave sensibly instead of
raising.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

import config
from persistence import repository as repo_mod

APP_STATE = "app_state"


def _state_id(visitor: str) -> str:
    """One active-project record per visitor.

    This was a single global row, which is where all of the cross-visitor
    interference came from: one person uploading a screenplay changed
    what everyone else was looking at, because "which project is active"
    was one value for the whole deployment.
    """
    return f"app_state:{visitor}"


class AppState(BaseModel):
    id: str
    active_project_id: str = config.PROJECT_ID


def current_project_id() -> str:
    """The project everything reads and writes by default.

    Falls back to the demo whenever the stored selection is missing or
    points at a project that no longer exists, so a deleted or reset
    project can never leave the application pointing at nothing.
    """
    from api.deps import get_repo
    from domain.models import Project

    from api import visitor

    repo = get_repo()
    state = repo.get(APP_STATE, _state_id(visitor.current()), AppState)
    candidate = state.active_project_id if state else config.PROJECT_ID

    if repo.get(repo_mod.PROJECTS, candidate, Project) is not None:
        return candidate
    return config.PROJECT_ID


def set_current_project_id(project_id: str) -> None:
    from api import visitor
    from api.deps import get_repo

    get_repo().put(
        APP_STATE,
        AppState(id=_state_id(visitor.current()), active_project_id=project_id),
    )


def clear() -> None:
    """Points the studio back at the demo. Used by reset-demo."""
    set_current_project_id(config.PROJECT_ID)


def get_active_project(repo=None) -> Optional["object"]:
    from api.deps import get_repo
    from domain.models import Project

    repo = repo or get_repo()
    return repo.get(repo_mod.PROJECTS, current_project_id(), Project)

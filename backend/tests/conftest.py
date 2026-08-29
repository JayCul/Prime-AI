"""Shared test fixtures.

The `repo` fixture points the application at a throwaway SQLite file
seeded with the demo film, so tests exercise the real repository and the
real seed rather than mocks, and never touch the developer's database.
"""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    from api import deps
    from persistence.repository import Repository
    from persistence.seed_aurora import seed

    r = Repository(tmp_path / "t.db")
    monkeypatch.setattr(deps, "_repo", r)
    seed(r)
    return r

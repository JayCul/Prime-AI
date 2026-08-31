"""Shared test fixtures.

The `repo` fixture points the application at a throwaway SQLite file
seeded with the demo film, so tests exercise the real repository and the
real seed rather than mocks, and never touch the developer's database.
"""

from __future__ import annotations

import pytest

# Load backend/.env before any test module is imported.
#
# Without this, whether the Postgres tests run depended on import order:
# they read PRIME_AI_TEST_DATABASE_URL at module import, and that variable
# only exists once something has imported `config`, which calls
# load_dotenv. Running the whole suite happened to import config first and
# the tests ran; running that one file alone did not, and they silently
# skipped. A suite that reports coverage differently depending on how it
# was invoked is worse than one that simply lacks it.
import config  # noqa: F401  (imported for its load_dotenv side effect)


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    from api import deps
    from persistence.repository import Repository
    from persistence.seed_aurora import seed

    r = Repository(tmp_path / "t.db")
    monkeypatch.setattr(deps, "_repo", r)
    seed(r)
    return r

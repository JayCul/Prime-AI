"""The Postgres backend must behave exactly like the SQLite one.

Deployment cannot use SQLite: a container's filesystem is ephemeral, so
the file is erased by every restart, taking uploaded screenplays and
finished analyses with it. The alternative was a paid persistent disk; a
free hosted Postgres does the same job for nothing.

Two layers of checking here, because a database server is not always
available:

  always   the dialect itself - placeholders and upsert syntax - which
           is where a silent SQL error would come from.
  opt-in   the whole repository contract against a REAL Postgres, run by
           setting PRIME_AI_TEST_DATABASE_URL. Skipped otherwise rather
           than quietly passing, so a green suite never implies the
           Postgres path was exercised when it was not.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest
from pydantic import BaseModel, Field

from persistence.repository import Repository
from persistence import repository as repo_mod

PG_URL = os.environ.get("PRIME_AI_TEST_DATABASE_URL", "").strip()


class Doc(BaseModel):
    id: str
    project_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    label: str = ""


# --- dialect: no server needed ----------------------------------------


def _fake_pg() -> Repository:
    """A Repository in Postgres mode without connecting.

    __new__ plus explicit attributes, because constructing normally would
    open a pool. Only the pure SQL-shaping methods are exercised.
    """
    r = Repository.__new__(Repository)
    r.is_postgres = True
    return r


def _fake_sqlite() -> Repository:
    r = Repository.__new__(Repository)
    r.is_postgres = False
    return r


def test_placeholders_are_translated_for_postgres():
    """Templates are written with '?'. Sending those to Postgres is a
    syntax error, and every query in the store would hit it."""
    sql = "SELECT body FROM documents WHERE collection = ? AND project_id = ?"
    assert _fake_pg()._sql(sql) == (
        "SELECT body FROM documents WHERE collection = %s AND project_id = %s"
    )


def test_placeholders_are_left_alone_for_sqlite():
    sql = "SELECT body FROM documents WHERE collection = ? AND id = ?"
    assert _fake_sqlite()._sql(sql) == sql


def test_upsert_uses_each_dialects_own_syntax():
    """"INSERT OR REPLACE" is SQLite-only; Postgres needs ON CONFLICT.
    Getting this wrong breaks every write."""
    pg = _fake_pg()._upsert_sql()
    assert "ON CONFLICT (collection, id) DO UPDATE" in pg
    assert "INSERT OR REPLACE" not in pg
    assert "?" not in pg, "Postgres upsert must not carry SQLite placeholders"

    lite = _fake_sqlite()._upsert_sql()
    assert lite.startswith("INSERT OR REPLACE")
    assert "%s" not in lite


def test_a_repository_needs_somewhere_to_store_things():
    with pytest.raises(ValueError):
        Repository()


# --- the real thing: opt-in -------------------------------------------

pg_only = pytest.mark.skipif(
    not PG_URL,
    reason="set PRIME_AI_TEST_DATABASE_URL to a Postgres DSN to run the real backend tests",
)


@pytest.fixture
def pg_repo():
    repo = Repository(dsn=PG_URL)
    # Isolate from anything already in the database, and from prior runs.
    with repo._conn() as conn:
        conn.execute("DELETE FROM documents WHERE project_id LIKE 'pgtest-%'")
    return repo


@pg_only
def test_round_trip_against_real_postgres(pg_repo):
    doc = Doc(id="d1", project_id="pgtest-a", label="hello")
    pg_repo.put("things", doc)

    got = pg_repo.get("things", "d1", Doc)
    assert got is not None and got.label == "hello"


@pg_only
def test_upsert_replaces_rather_than_duplicating(pg_repo):
    """The behaviour "INSERT OR REPLACE" gives on SQLite. Without a
    matching ON CONFLICT clause Postgres raises a duplicate key error
    instead, and every second write to a row would fail."""
    pg_repo.put("things", Doc(id="d1", project_id="pgtest-a", label="first"))
    pg_repo.put("things", Doc(id="d1", project_id="pgtest-a", label="second"))

    rows = pg_repo.list("things", Doc, project_id="pgtest-a")
    assert len(rows) == 1
    assert rows[0].label == "second"


@pg_only
def test_listing_counting_and_scoping(pg_repo):
    pg_repo.put("things", Doc(id="a1", project_id="pgtest-a"))
    pg_repo.put("things", Doc(id="a2", project_id="pgtest-a"))
    pg_repo.put("things", Doc(id="b1", project_id="pgtest-b"))

    assert len(pg_repo.list("things", Doc, project_id="pgtest-a")) == 2
    assert pg_repo.count("things", "pgtest-a") == 2
    assert pg_repo.count("things", "pgtest-b") == 1
    assert len(pg_repo.list("things", Doc, project_id="pgtest-a", limit=1)) == 1


@pg_only
def test_search_and_deletes(pg_repo):
    pg_repo.put("things", Doc(id="s1", project_id="pgtest-a", label="Lighthouse"))
    pg_repo.put("things", Doc(id="s2", project_id="pgtest-a", label="Harbour"))

    assert [d.id for d in pg_repo.search("things", Doc, "pgtest-a", "lighthouse")] == ["s1"]

    pg_repo.delete("things", "s1")
    assert pg_repo.get("things", "s1", Doc) is None

    pg_repo.clear_collection("things", "pgtest-a")
    assert pg_repo.count("things", "pgtest-a") == 0


@pg_only
def test_the_atomic_swap_rolls_back_on_failure(pg_repo):
    """The guarantee that stops a failed screenplay load from gutting a
    project. It relies on transaction semantics, which differ between the
    two drivers, so it needs checking on both."""
    pg_repo.put("keep", Doc(id="k1", project_id="pgtest-a"))

    class Exploding(Doc):
        def model_dump_json(self, **kw):  # type: ignore[override]
            raise RuntimeError("serialisation failed mid-swap")

    with pytest.raises(RuntimeError):
        pg_repo.replace_collections_and_put(
            "pgtest-a", ("keep",), "keep", Exploding(id="k2", project_id="pgtest-a")
        )

    assert pg_repo.count("keep", "pgtest-a") == 1, "a failed swap destroyed existing data"


def test_closing_a_sqlite_repository_is_a_harmless_no_op(tmp_path):
    """close() is called unconditionally on shutdown, so it must be safe
    for the backend that holds nothing open."""
    repo = Repository(db_path=tmp_path / "t.db")
    repo.close()
    repo.close()
    # Still usable: SQLite connects per call.
    repo.put("things", Doc(id="x", project_id="p"))
    assert repo.get("things", "x", Doc) is not None


@pg_only
def test_closing_releases_the_pool_and_is_idempotent():
    """psycopg_pool's workers are non-daemon threads. Leaving them
    running made the interpreter wait on each at exit, warning
    "couldn't stop thread ... within 5.0 seconds" - about 20s on a short
    script, and on a container a slow shutdown during every deploy."""
    repo = Repository(dsn=PG_URL)
    assert repo._pool is not None
    repo.close()
    assert repo._pool is None
    repo.close()  # must not raise

"""Persistence for Prime AI.

Deliberately a thin, typed document store rather than a full relational
mapping. The domain models are already Pydantic, the access patterns are
overwhelmingly "give me every X for this project", and the project is
time-boxed. So each model is stored as JSON in a single table keyed by
(collection, id, project_id), with Pydantic doing validation on the way
in and out.

The tradeoff, recorded honestly: this gives up SQL-level querying and
referential integrity in exchange for near-zero mapping code and no
migrations. If Prime AI ever needed multi-tenant scale or complex
queries, this is the seam to replace - everything above talks to the
Repository interface, not to a particular database.

TWO BACKENDS, one table, identical SQL bar the dialect:

  SQLite    a local file. The default, and what every test runs against,
            so development needs no database server.
  Postgres  when DATABASE_URL is set. Deployment needs this because a
            container filesystem is ephemeral: on Render, a SQLite file
            written beside the code is erased by every deploy and every
            restart, taking uploaded screenplays and completed analyses
            with it. The alternative was a paid persistent disk; a free
            Neon database does the same job and costs nothing.

Postgres is a plain database, not an AI service, so it sits inside the
hackathon's "non-AI third-party services (hosting, databases,
frameworks) are permitted" allowance.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class Repository:
    """Document store over SQLite or Postgres.

    Safe for FastAPI's threadpool: a lock guards writes. SQLite opens a
    connection per call against a shared file; Postgres uses a pool,
    because Neon is a network hop away and one TLS handshake per query
    would dominate a run that issues hundreds of them.
    """

    def __init__(self, db_path: Optional[Path] = None, dsn: str = ""):
        if not db_path and not dsn:
            raise ValueError("Repository needs either a db_path or a dsn")
        self.db_path = db_path
        self.dsn = dsn
        self.is_postgres = bool(dsn)
        self._lock = threading.Lock()
        self._pool = None
        if self.is_postgres:
            self._pool = self._make_pool(dsn)
        self._ensure_schema()

    # --- dialect ----------------------------------------------------------

    @staticmethod
    def _make_pool(dsn: str):
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row

        # Small, because a free Neon project caps connections and a single
        # backend instance does not need many. Opened eagerly so a bad
        # DATABASE_URL fails at boot rather than on the first request.
        return ConnectionPool(
            dsn, min_size=1, max_size=5, kwargs={"row_factory": dict_row}, open=True
        )

    @property
    def _ph(self) -> str:
        """Parameter placeholder for the active dialect."""
        return "%s" if self.is_postgres else "?"

    def _sql(self, sql: str) -> str:
        """Templates carry '?'; Postgres wants '%s'."""
        return sql.replace("?", "%s") if self.is_postgres else sql

    @contextmanager
    def _conn(self) -> Iterator[Any]:
        """Yields a connection that commits on success and rolls back on
        error, for either backend."""
        if self.is_postgres:
            with self._pool.connection() as conn:  # type: ignore[union-attr]
                yield conn  # psycopg commits/rolls back on block exit
            return

        conn = sqlite3.connect(self.db_path, timeout=10)  # type: ignore[arg-type]
        conn.row_factory = sqlite3.Row
        try:
            with conn:  # commits on success, rolls back on exception
                yield conn
        finally:
            conn.close()

    def close(self) -> None:
        """Releases the Postgres pool.

        Not optional housekeeping: psycopg_pool runs non-daemon worker
        threads, so without this the interpreter waits on each one at
        exit and warns "couldn't stop thread ... within 5.0 seconds".
        Observed as a ~20s hang on a short script, and on a container
        that is a slow shutdown during every deploy, which is how a
        platform ends up sending SIGKILL mid-restart.

        Safe to call more than once, and a no-op on SQLite, which holds
        nothing open between calls.
        """
        pool, self._pool = self._pool, None
        if pool is not None:
            pool.close()

    def __enter__(self) -> "Repository":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _upsert_sql(self) -> str:
        if self.is_postgres:
            return (
                "INSERT INTO documents (collection, id, project_id, body, created_at) "
                "VALUES (%s,%s,%s,%s,%s) "
                "ON CONFLICT (collection, id) DO UPDATE SET "
                "project_id = EXCLUDED.project_id, body = EXCLUDED.body, "
                "created_at = EXCLUDED.created_at"
            )
        return (
            "INSERT OR REPLACE INTO documents "
            "(collection, id, project_id, body, created_at) VALUES (?,?,?,?,?)"
        )

    def _ensure_schema(self) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    collection TEXT NOT NULL,
                    id         TEXT NOT NULL,
                    project_id TEXT,
                    body       TEXT NOT NULL,
                    created_at TEXT,
                    PRIMARY KEY (collection, id)
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_docs_project "
                "ON documents (collection, project_id, created_at)"
            )

    # --- writes -----------------------------------------------------------

    def put(self, collection: str, item: BaseModel) -> BaseModel:
        project_id = getattr(item, "project_id", None) or getattr(item, "id", None)
        created_at = getattr(item, "created_at", None)
        with self._lock, self._conn() as conn:
            conn.execute(
                self._upsert_sql(),
                (
                    collection,
                    item.id,  # type: ignore[attr-defined]
                    project_id,
                    item.model_dump_json(),
                    created_at.isoformat() if created_at else None,
                ),
            )
        return item

    def put_many(self, collection: str, items: Iterable[BaseModel]) -> None:
        for item in items:
            self.put(collection, item)

    def delete(self, collection: str, item_id: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                self._sql("DELETE FROM documents WHERE collection = ? AND id = ?"),
                (collection, item_id),
            )

    def clear_project(self, project_id: str) -> None:
        """Used by Demo Mode reset."""
        with self._lock, self._conn() as conn:
            conn.execute(self._sql("DELETE FROM documents WHERE project_id = ?"), (project_id,))

    def clear_collection(self, collection: str, project_id: str) -> None:
        with self._lock, self._conn() as conn:
            conn.execute(
                self._sql("DELETE FROM documents WHERE collection = ? AND project_id = ?"),
                (collection, project_id),
            )

    def replace_collections_and_put(
        self,
        project_id: str,
        collections_to_clear: Iterable[str],
        collection: str,
        item: BaseModel,
    ) -> None:
        """Clears several collections and writes one document ATOMICALLY.

        Exists because doing this as separate calls is genuinely
        dangerous: loading a new screenplay clears the previous film's
        data and then updates the project record, and a failure between
        those two steps left the app with a gutted project and no way
        back. Observed for real. sqlite3's context manager commits on
        success and rolls back on exception, so either the whole swap
        lands or none of it does.
        """
        with self._lock, self._conn() as conn:
            for name in collections_to_clear:
                conn.execute(
                    self._sql("DELETE FROM documents WHERE collection = ? AND project_id = ?"),
                    (name, project_id),
                )
            created_at = getattr(item, "created_at", None)
            conn.execute(
                self._upsert_sql(),
                (
                    collection,
                    item.id,  # type: ignore[attr-defined]
                    project_id,
                    item.model_dump_json(),
                    created_at.isoformat() if created_at else None,
                ),
            )

    # --- reads ------------------------------------------------------------

    def get(self, collection: str, item_id: str, model: Type[T]) -> Optional[T]:
        with self._conn() as conn:
            row = conn.execute(
                self._sql("SELECT body FROM documents WHERE collection = ? AND id = ?"),
                (collection, item_id),
            ).fetchone()
        return model.model_validate_json(row["body"]) if row else None

    def list(
        self,
        collection: str,
        model: Type[T],
        project_id: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> list[T]:
        sql = "SELECT body FROM documents WHERE collection = ?"
        params: list[object] = [collection]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(project_id)
        sql += " ORDER BY created_at ASC, id ASC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)

        with self._conn() as conn:
            rows = conn.execute(self._sql(sql), params).fetchall()
        return [model.model_validate_json(row["body"]) for row in rows]

    def count(self, collection: str, project_id: Optional[str] = None) -> int:
        sql = "SELECT COUNT(*) AS n FROM documents WHERE collection = ?"
        params: list[object] = [collection]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(project_id)
        with self._conn() as conn:
            return int(conn.execute(self._sql(sql), params).fetchone()["n"])

    def search(
        self,
        collection: str,
        model: Type[T],
        project_id: str,
        needle: str,
        limit: int = 20,
    ) -> list[T]:
        """Substring search over the stored JSON. Crude but genuinely
        useful for the memory-retrieval tool, and honest about what it
        is: no embeddings, no pretence of semantic search."""
        with self._conn() as conn:
            rows = conn.execute(
                self._sql(
                    "SELECT body FROM documents "
                    "WHERE collection = ? AND project_id = ? AND lower(body) LIKE ? "
                    "ORDER BY created_at DESC LIMIT ?"
                ),
                (collection, project_id, f"%{needle.lower()}%", limit),
            ).fetchall()
        return [model.model_validate_json(row["body"]) for row in rows]


# Collection name constants, so a typo is an ImportError rather than a
# silently empty result set.
PROJECTS = "projects"
SCENES = "scenes"
CHARACTERS = "characters"
LOCATIONS = "locations"
CAST = "cast"
CREW = "crew"
REQUIREMENTS = "requirements"
CONSTRAINTS = "constraints"
RISKS = "risks"
SCHEDULES = "schedules"
BUDGETS = "budgets"
RESEARCH = "research"
CONTINUITY = "continuity"
DECISIONS = "decisions"
APPROVALS = "approvals"
AGENTS = "agents"
TASKS = "tasks"
EVENTS = "events"
MEMORY = "memory"
OBJECTIVES = "objectives"
RUNS = "runs"

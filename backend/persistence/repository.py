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
Repository interface, not to SQLite.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Iterable, Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class Repository:
    """SQLite-backed store. Safe for FastAPI's threadpool: a lock guards
    writes and connections are created per call with a shared file."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._lock = threading.Lock()
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_schema(self) -> None:
        with self._lock, self._connect() as conn:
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
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO documents "
                "(collection, id, project_id, body, created_at) VALUES (?,?,?,?,?)",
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
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM documents WHERE collection = ? AND id = ?",
                (collection, item_id),
            )

    def clear_project(self, project_id: str) -> None:
        """Used by Demo Mode reset."""
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM documents WHERE project_id = ?", (project_id,))

    def clear_collection(self, collection: str, project_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "DELETE FROM documents WHERE collection = ? AND project_id = ?",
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
        with self._lock, self._connect() as conn:
            for name in collections_to_clear:
                conn.execute(
                    "DELETE FROM documents WHERE collection = ? AND project_id = ?",
                    (name, project_id),
                )
            created_at = getattr(item, "created_at", None)
            conn.execute(
                "INSERT OR REPLACE INTO documents "
                "(collection, id, project_id, body, created_at) VALUES (?,?,?,?,?)",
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
        with self._connect() as conn:
            row = conn.execute(
                "SELECT body FROM documents WHERE collection = ? AND id = ?",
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

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [model.model_validate_json(row["body"]) for row in rows]

    def count(self, collection: str, project_id: Optional[str] = None) -> int:
        sql = "SELECT COUNT(*) AS n FROM documents WHERE collection = ?"
        params: list[object] = [collection]
        if project_id is not None:
            sql += " AND project_id = ?"
            params.append(project_id)
        with self._connect() as conn:
            return int(conn.execute(sql, params).fetchone()["n"])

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
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT body FROM documents "
                "WHERE collection = ? AND project_id = ? AND lower(body) LIKE ? "
                "ORDER BY created_at DESC LIMIT ?",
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

"""Prime AI backend entrypoint.

Run:  .venv/Scripts/python.exe -m uvicorn app:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from api import crisis, projects, script_upload, stream
from api.deps import bootstrap


@asynccontextmanager
async def lifespan(app: FastAPI):
    bootstrap()  # create schema + seed Project Aurora (idempotent)
    try:
        yield
    finally:
        # Release the Postgres pool. Its worker threads are non-daemon,
        # so leaving them running makes shutdown hang for seconds, which
        # on a container turns every deploy into a race against SIGKILL.
        from api.deps import get_repo

        get_repo().close()


app = FastAPI(
    title="Prime AI",
    description="The Autonomous Operating System for Film Production",
    lifespan=lifespan,
)

# Defaults to permissive, because a deploy preview's hostname is not known
# in advance and the app sends no cookies or auth headers. Set
# PRIME_AI_ALLOWED_ORIGINS to a comma-separated list to lock it down.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(projects.router)
app.include_router(stream.router)
app.include_router(script_upload.router)
app.include_router(crisis.router)


@app.get("/health")
async def health() -> dict:
    """Liveness plus an honest report of which integrations are actually
    configured, so a misconfigured demo fails loudly rather than silently
    degrading."""
    return {
        "status": "ok",
        "service": "prime-ai",
        "director_model": config.DIRECTOR_MODEL,
        "specialist_model": config.SPECIALIST_MODEL,
        "parallel_configured": config.parallel_configured(),
    }

"""Prime AI backend entrypoint.

Run:  .venv/Scripts/python.exe -m uvicorn app:app --reload --port 8000
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Phase 2 creates the schema and seeds Project Aurora here.
    yield


app = FastAPI(
    title="Prime AI",
    description="The Autonomous Operating System for Film Production",
    lifespan=lifespan,
)

# Permissive for local dev and the hackathon demo (Cloud Run preview URLs
# aren't known in advance). Tighten to explicit origins for any real
# deployment.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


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

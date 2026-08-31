"""Prime AI backend entrypoint.

Run:  .venv/Scripts/python.exe -m uvicorn app:app --reload --port 8000
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from api import crisis, projects, script_upload, stream, visitor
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

# Reads the anonymous workspace id off every request before anything
# else runs, so a background analysis started by that request inherits it
# through the copied context.
app.middleware("http")(visitor.visitor_middleware)

# Defaults to permissive, because a deploy preview's hostname is not known
# in advance and the app sends no cookies or auth headers. Set
# PRIME_AI_ALLOWED_ORIGINS to a comma-separated list to lock it down.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


app.include_router(projects.router)
app.include_router(stream.router)
app.include_router(script_upload.router)
app.include_router(crisis.router)


def _container_memory() -> dict:
    """Resident memory and the cgroup limit, read from inside.

    Guessing at memory from a laptop is useless: the local process peaked
    at 140MB on Windows while the container died repeatedly. These are
    Linux-only files, so this returns nothing useful in development,
    which is fine - it exists for the deployed instance.
    """
    out: dict = {}
    try:
        with open("/proc/self/status") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    out["rss_mb"] = round(int(line.split()[1]) / 1024, 1)
                    break
    except OSError:
        pass
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            raw = open(path).read().strip()
            if raw.isdigit():
                limit = int(raw)
                if limit < (1 << 62):  # "max" shows as an absurd number
                    out["limit_mb"] = round(limit / 1024 / 1024, 1)
            break
        except OSError:
            continue
    if "rss_mb" in out and "limit_mb" in out:
        out["used_percent"] = round(out["rss_mb"] / out["limit_mb"] * 100, 1)
    return out


@app.get("/health/runtime")
async def health_runtime() -> dict:
    """What the container is actually doing, as opposed to configured to
    do. Added because an analysis kept killing the instance with no
    Python error, and every hypothesis about why was unfalsifiable from
    outside."""
    from orchestration import runner

    return {
        "max_concurrency": config.MAX_CONCURRENCY,
        "run_timeout_seconds": config.RUN_TIMEOUT_SECONDS,
        "objective_running": runner.is_running(),
        "memory": _container_memory(),
        "database": "postgres" if config.DATABASE_URL else "sqlite",
    }


@app.get("/health/vertex")
async def health_vertex() -> dict:
    """Proves Vertex works IN THIS CONTAINER, with one tiny call.

    /health only reports configuration, so it stayed green while every
    analysis killed the instance. This isolates the variable: if one
    minimal model call also kills it, the problem is the model client
    itself rather than the volume or concurrency of a full run.

    Deliberately small: one sentence, one model, no tools, no agents.
    """
    import asyncio
    import time

    started = time.monotonic()
    try:
        from google import genai

        client = genai.Client(
            vertexai=True,
            project=os.environ.get("GOOGLE_CLOUD_PROJECT", ""),
            location=os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1"),
        )
        # Off the event loop: the SDK does synchronous auth and transport
        # work, and blocking here would stall the health checks that
        # decide whether this instance stays alive.
        reply = await asyncio.to_thread(
            lambda: client.models.generate_content(
                model=config.SPECIALIST_MODEL, contents="Reply with the word OK."
            )
        )
        return {
            "vertex": "ok",
            "model": config.SPECIALIST_MODEL,
            "reply": (reply.text or "").strip()[:40],
            "seconds": round(time.monotonic() - started, 2),
        }
    except Exception as exc:
        # Returned rather than raised, so a failure is visible in the
        # browser instead of only in the logs.
        return {
            "vertex": "failed",
            "error": f"{type(exc).__name__}: {exc}"[:400],
            "seconds": round(time.monotonic() - started, 2),
        }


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

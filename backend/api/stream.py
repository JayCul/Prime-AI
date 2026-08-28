"""Live event stream + objective execution.

SSE rather than request/response. In the previous project the chat API
was synchronous and nothing rendered until the whole turn finished; here
the live agent collaboration IS the product, so events must reach the UI
as they happen.
"""

from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from orchestration import events, runner
from tools.project_tools import PROJECT_ID

router = APIRouter(prefix="/api", tags=["agents"])


class ObjectiveRequest(BaseModel):
    text: str = "Prepare Project Aurora for production."


@router.post("/objectives")
async def submit_objective(body: ObjectiveRequest) -> dict:
    """Kicks off an objective. Returns immediately; progress arrives on
    /api/stream so the UI is never blocked waiting for agents."""
    if runner.is_running():
        return {"accepted": False, "reason": "an objective is already running"}

    asyncio.create_task(runner.run_objective(body.text))
    return {"accepted": True}


@router.get("/events")
async def list_events(limit: int = 200) -> list[dict]:
    """Persisted timeline, for page loads and for recovering anything a
    live subscriber missed."""
    return [e.model_dump(mode="json") for e in events.recent(PROJECT_ID, limit)]


@router.get("/stream")
async def stream():
    """Server-Sent Events: every agent event, as it happens."""

    async def publisher():
        queue = events.subscribe()
        try:
            # Replay recent history first so a client connecting mid-run
            # sees the whole story, not just the tail.
            for event in events.recent(PROJECT_ID, 50):
                yield {"event": "agent", "data": event.model_dump_json()}

            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield {"event": "agent", "data": event.model_dump_json()}
                except asyncio.TimeoutError:
                    # Keepalive: proxies drop idle SSE connections.
                    yield {"event": "ping", "data": json.dumps({"ok": True})}
        finally:
            events.unsubscribe(queue)

    return EventSourceResponse(publisher())


@router.get("/status")
async def status() -> dict:
    return {"objective_running": runner.is_running()}

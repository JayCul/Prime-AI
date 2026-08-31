"""Live event stream + objective execution.

SSE rather than request/response. In the previous project the chat API
was synchronous and nothing rendered until the whole turn finished; here
the live agent collaboration IS the product, so events must reach the UI
as they happen.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
import asyncio
import json

from fastapi import APIRouter
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from api.deps import get_repo
from domain.models import AnalysisRun, Project
from orchestration import events, runner
from persistence import repository as repo_mod

router = APIRouter(prefix="/api", tags=["agents"])


class ObjectiveRequest(BaseModel):
    text: str = "Prepare Project Aurora for production."


@router.post("/objectives")
async def submit_objective(body: ObjectiveRequest) -> dict:
    """Kicks off an objective. Returns immediately; progress arrives on
    /api/stream so the UI is never blocked waiting for agents."""
    if runner.is_running():
        return {"accepted": False, "reason": "an objective is already running"}

    # Label the run by what it actually analysed, so history distinguishes
    # an uploaded screenplay from the bundled demo.
    project = get_repo().get(repo_mod.PROJECTS, current_project_id(), Project)
    has_upload = bool(project and project.screenplay_text)
    source_label = "Uploaded screenplay" if has_upload else "Project Aurora (demo)"

    task = asyncio.create_task(runner.run_objective(body.text, source_label=source_label))
    runner.register_task(task)
    return {"accepted": True, "source": source_label}


@router.post("/objectives/cancel")
async def cancel_objective() -> dict:
    """Stops an in-flight run. Without this, a hung agent wedges the whole
    studio until the process is restarted."""
    cancelled = await runner.cancel_current()
    return {"cancelled": cancelled}


@router.get("/runs")
async def list_runs(limit: int = 25) -> list[dict]:
    """Analysis history, newest first."""
    runs = get_repo().list(repo_mod.RUNS, AnalysisRun, project_id=current_project_id())
    runs.sort(key=lambda r: r.started_at, reverse=True)
    return [r.model_dump(mode="json") for r in runs[:limit]]


@router.get("/events")
async def list_events(limit: int = 200) -> list[dict]:
    """Persisted timeline, for page loads and for recovering anything a
    live subscriber missed."""
    return [e.model_dump(mode="json") for e in events.recent(current_project_id(), limit)]


@router.get("/stream")
async def stream(visitor: str = ""):
    """Server-Sent Events: every agent event, as it happens.

    Takes the workspace id from the query string because EventSource
    cannot send custom headers. Without it the stream would run as the
    shared workspace and replay the demo's events into someone's private
    one.
    """
    from api import visitor as visitor_ctx

    if visitor:
        visitor_ctx.set_current(visitor)

    async def publisher():
        queue = events.subscribe()
        try:
            # Replay recent history first so a client connecting mid-run
            # sees the whole story, not just the tail.
            for event in events.recent(current_project_id(), 50):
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
    """Cheap poll target for the shell.

    `last_completed_run_id` is what the sidebar uses to decide which
    sections carry unseen results: it changes exactly once per finished
    analysis, so the UI can mark sections new without guessing from
    counts, which also move when a human edits something.
    """
    repo = get_repo()
    runs = repo.list(repo_mod.RUNS, AnalysisRun, project_id=current_project_id())
    finished = [r for r in runs if r.finished_at is not None]
    finished.sort(key=lambda r: r.finished_at)  # type: ignore[arg-type,return-value]
    return {
        "objective_running": runner.is_running(),
        "last_completed_run_id": finished[-1].id if finished else None,
    }


class DecisionResolution(BaseModel):
    approved: bool
    note: str = ""


@router.get("/decisions")
async def list_decisions(only_pending: bool = False) -> list[dict]:
    """Decisions, newest first. `only_pending` returns just those awaiting
    a human."""
    from tools import decision_tools as dt

    rows = dt.list_decisions(only_pending=only_pending)
    return list(reversed(rows))


@router.post("/decisions/{decision_id}/resolve")
async def resolve_decision(decision_id: str, body: DecisionResolution) -> dict:
    """Approve or reject. Called only from the UI - an agent resolving its
    own proposal would defeat the point of the gate."""
    from tools import decision_tools as dt

    return dt.resolve_decision(decision_id, approved=body.approved, note=body.note)


@router.post("/recovery")
async def start_recovery() -> dict:
    """Kicks off the crisis-recovery graph."""
    if runner.is_running():
        return {"accepted": False, "reason": "an objective is already running"}

    task = asyncio.create_task(runner.run_recovery())
    runner.register_task(task)
    return {"accepted": True}

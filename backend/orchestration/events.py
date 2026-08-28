"""Event bus: persist every agent event, and fan it out live to the UI.

Two consumers, one source of truth:
  - the Activity timeline reads persisted AgentEvent rows
  - the live Agent Activity panel subscribes to the in-process broadcast

Persisting first and broadcasting second matters. If the process dies
mid-objective, the timeline still shows exactly how far the agents got,
rather than the UI having displayed work that left no trace.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from api.deps import get_repo
from domain.enums import AgentRole, EventType
from domain.models import AgentEvent
from persistence import repository as repo_mod

# Live subscribers (SSE connections). Bounded so a stalled browser tab
# cannot grow memory without limit; the timeline endpoint is the recovery
# path if a subscriber misses events.
_subscribers: set[asyncio.Queue[AgentEvent]] = set()
_QUEUE_MAXSIZE = 500


def subscribe() -> asyncio.Queue[AgentEvent]:
    queue: asyncio.Queue[AgentEvent] = asyncio.Queue(maxsize=_QUEUE_MAXSIZE)
    _subscribers.add(queue)
    return queue


def unsubscribe(queue: asyncio.Queue[AgentEvent]) -> None:
    _subscribers.discard(queue)


def emit(
    project_id: str,
    type: EventType,
    message: str,
    *,
    actor: Optional[AgentRole] = None,
    task_id: Optional[str] = None,
    tool_name: Optional[str] = None,
    duration_ms: Optional[int] = None,
    detail: Optional[dict[str, Any]] = None,
) -> AgentEvent:
    """Record an event and push it to live subscribers.

    Synchronous on purpose: agents call this from inside tools, and making
    it awaitable would force every tool to be async for no benefit.
    """
    event = AgentEvent(
        project_id=project_id,
        type=type,
        actor=actor,
        message=message,
        task_id=task_id,
        tool_name=tool_name,
        duration_ms=duration_ms,
        detail=detail or {},
    )
    get_repo().put(repo_mod.EVENTS, event)

    for queue in list(_subscribers):
        try:
            queue.put_nowait(event)
        except asyncio.QueueFull:
            # Drop for this subscriber rather than blocking the agent that
            # is mid-task. The persisted timeline remains complete.
            pass

    return event


def recent(project_id: str, limit: int = 200) -> list[AgentEvent]:
    events = get_repo().list(repo_mod.EVENTS, AgentEvent, project_id=project_id)
    return events[-limit:]

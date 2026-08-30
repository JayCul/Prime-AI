"""Bounding an agent's runtime without losing the whole objective.

ADK enforces a node's `timeout` by racing the node's event loop and
raising `NodeTimeoutError` when it wins. That exception propagates out of
`Runner.run_async` and aborts the entire graph, so a single slow
specialist took the run down with it: no synthesis, no readiness figure,
no executive summary. Observed for real on Finance, in one run out of
three.

That is the opposite of what per-node bounds are for. The point of
bounding each node was that one stuck agent should fail its OWN node and
let the graph carry on, which is the difference between a degraded result
and no result. ADK offers no continue-on-error policy on a node or a
workflow - `RetryConfig` retries and then still raises - so the timeout
has to become a normal completion before ADK's node runner ever sees it.

That is what this wrapper does. It drives the wrapped agent itself,
enforcing a deadline across the whole run rather than per event, and on
expiry it stops iterating and returns cleanly. Everything the agent
emitted before the deadline is already downstream, so a specialist that
managed nine of its twelve tool calls contributes those nine rather than
nothing.

What it deliberately does NOT do is fabricate a result. A timed-out agent
writes no `output_key`, so its structured output is simply absent, the
runner reports it as incomplete, and the Studio Director is told which
specialists did not finish. A partial analysis that says so is useful; a
partial analysis that looks complete is not.
"""

from __future__ import annotations

import asyncio
import time
from typing import AsyncGenerator

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from pydantic import PrivateAttr

# Names of agents that ran out of time during the current run.
#
# A module-level registry rather than session state, because writing to
# `ctx.session.state` in place does NOT persist: ADK's session service
# only records state carried on an event's `state_delta`, so the runner
# re-read the session afterwards and found nothing. Verified on a live
# run with a forced timeout - the per-agent event fired but the run
# record's blocking issues came back empty.
#
# Safe as module state because the runner is single-flight: `_running`
# rejects a second objective while one is in progress. Reset explicitly
# at the start of each run rather than cleared at the end, so a crashed
# run cannot leak its timeouts into the next one's report.
_timed_out: list[str] = []


def reset() -> None:
    """Called by the runner before each objective."""
    _timed_out.clear()


def timed_out_agents() -> list[str]:
    """Agents that ran out of time during the run just finished."""
    return list(_timed_out)


class TimeBoundedAgent(BaseAgent):
    """Runs one agent under a deadline, degrading instead of exploding."""

    budget_seconds: float = 120.0

    _inner: BaseAgent = PrivateAttr()

    def __init__(self, *, agent: BaseAgent, budget_seconds: float, **kwargs):
        # The wrapped agent goes in as a sub-agent so ADK's agent tree
        # stays well-formed (parent_agent is set for us); it is never
        # auto-invoked, because this class drives it explicitly below.
        super().__init__(
            name=kwargs.pop("name", None) or f"{agent.name}_bounded",
            description=agent.description,
            sub_agents=[agent],
            budget_seconds=budget_seconds,
            **kwargs,
        )
        self._inner = agent

    async def _run_async_impl(
        self, ctx: InvocationContext
    ) -> AsyncGenerator[Event, None]:
        deadline = time.monotonic() + self.budget_seconds
        agen = self._inner.run_async(ctx)
        timed_out = False

        try:
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    break
                try:
                    # Bound the WAIT for the next event, against a
                    # deadline for the whole run. Bounding each event
                    # separately would let an agent that emits steadily
                    # run forever.
                    event = await asyncio.wait_for(agen.__anext__(), remaining)
                except StopAsyncIteration:
                    break
                except asyncio.TimeoutError:
                    timed_out = True
                    break
                # Already-produced work is kept: this is what makes the
                # result partial rather than absent.
                yield event
        finally:
            await agen.aclose()

        if timed_out:
            self._record_timeout(ctx)

    def _record_timeout(self, ctx: InvocationContext) -> None:
        """Leaves a trace the rest of the system can act on.

        Two readers: the registry, so the runner can mark the whole
        analysis as partial in its report, and a domain event, so the
        live activity panel shows it as it happens rather than only once
        the run ends.
        """
        from domain.enums import EventType
        from orchestration import events
        from persistence.active_project import current_project_id

        inner_name = self._inner.name

        if inner_name not in _timed_out:
            _timed_out.append(inner_name)

        try:
            events.emit(
                current_project_id(),
                EventType.TASK_FAILED,
                f"{_readable(inner_name)} ran out of time after "
                f"{int(self.budget_seconds)}s. The analysis continues without its "
                f"report, so treat this section as incomplete rather than empty.",
                actor=_role_for(inner_name),
            )
        except Exception:  # pragma: no cover
            pass


def _readable(agent_name: str) -> str:
    return agent_name.replace("_agent", "").replace("_", " ").strip().title()


def _role_for(agent_name: str):
    from domain.enums import AgentRole

    for role in AgentRole:
        if role.value in agent_name:
            return role
    return AgentRole.STUDIO_DIRECTOR

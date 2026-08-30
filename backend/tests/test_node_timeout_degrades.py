"""A slow agent must cost its own node, not the whole objective.

ADK enforces a node's `timeout` by raising NodeTimeoutError, which
propagates out of Runner.run_async and aborts the entire graph. Observed
for real: Finance hit its 120s budget and took the objective with it, so
there was no synthesis, no readiness figure and no executive summary,
in one run out of three.

These run a genuinely hanging agent through a real ADK Workflow rather
than mocking the timeout, because the thing being tested is exactly how
ADK behaves at the boundary.
"""

from __future__ import annotations

import asyncio
from typing import AsyncGenerator

import pytest
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.adk.runners import InMemoryRunner
from google.adk.workflow import Edge, START, Workflow, node
from google.genai import types

from orchestration import resilient
from orchestration.resilient import TimeBoundedAgent

APP = "timeout_test"
USER = "tester"


def _say(author: str, text: str) -> Event:
    return Event(author=author, content=types.Content(role="model", parts=[types.Part(text=text)]))


class Hangs(BaseAgent):
    """Emits some real work, then never finishes."""

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        yield _say(self.name, "partial work one")
        yield _say(self.name, "partial work two")
        await asyncio.sleep(3600)
        yield _say(self.name, "never reached")  # pragma: no cover


class Fast(BaseAgent):
    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        yield _say(self.name, f"{self.name} ran")


async def _run(workflow: Workflow) -> list[Event]:
    runner = InMemoryRunner(agent=workflow, app_name=APP)
    session = await runner.session_service.create_session(app_name=APP, user_id=USER)
    collected: list[Event] = []
    async for event in runner.run_async(
        user_id=USER,
        session_id=session.id,
        new_message=types.Content(role="user", parts=[types.Part(text="go")]),
    ):
        collected.append(event)
    return collected


def _texts(events: list[Event]) -> str:
    out = []
    for e in events:
        for part in (getattr(e.content, "parts", None) or []):
            if getattr(part, "text", None):
                out.append(part.text)
    return " | ".join(out)


@pytest.mark.asyncio
async def test_adk_node_timeout_aborts_the_whole_graph():
    """Characterises the behaviour being worked around. If a future ADK
    version gains a continue-on-error policy this test fails, which is
    the signal to delete TimeBoundedAgent rather than keep maintaining
    it."""
    from google.adk.workflow._errors import NodeTimeoutError

    slow = node(Hangs(name="slow"), name="slow", timeout=0.4)
    after = node(Fast(name="after"), name="after")
    workflow = Workflow(
        name="raises",
        edges=[Edge(from_node=START, to_node=slow), Edge(from_node=slow, to_node=after)],
    )

    with pytest.raises(NodeTimeoutError):
        await _run(workflow)


@pytest.mark.asyncio
async def test_a_bounded_agent_lets_the_graph_reach_the_next_node():
    """The fix. Same hanging agent, same budget, but synthesis still
    runs."""
    slow = node(TimeBoundedAgent(agent=Hangs(name="slow"), budget_seconds=0.4), name="slow")
    after = node(Fast(name="after"), name="after")
    workflow = Workflow(
        name="degrades",
        edges=[Edge(from_node=START, to_node=slow), Edge(from_node=slow, to_node=after)],
    )

    events = await _run(workflow)
    assert "after ran" in _texts(events), "the downstream node never executed"


@pytest.mark.asyncio
async def test_work_produced_before_the_deadline_is_kept():
    """Partial, not empty: an agent that got most of the way through
    contributes what it finished."""
    slow = node(TimeBoundedAgent(agent=Hangs(name="slow"), budget_seconds=0.4), name="slow")
    workflow = Workflow(name="partial", edges=[Edge(from_node=START, to_node=slow)])

    text = _texts(await _run(workflow))
    assert "partial work one" in text
    assert "partial work two" in text
    assert "never reached" not in text


@pytest.mark.asyncio
async def test_an_agent_that_finishes_in_time_is_untouched():
    """The wrapper must be invisible on the happy path, which is every
    run that is not pathological."""
    fast = node(TimeBoundedAgent(agent=Fast(name="quick"), budget_seconds=30), name="quick")
    workflow = Workflow(name="happy", edges=[Edge(from_node=START, to_node=fast)])

    assert "quick ran" in _texts(await _run(workflow))


@pytest.mark.asyncio
async def test_the_timeout_is_recorded_rather_than_silently_swallowed(repo):
    """A degraded run that looks complete is worse than one that failed,
    so the incompleteness has to be visible."""
    from domain.enums import EventType
    from domain.models import AgentEvent
    from persistence import repository as repo_mod
    from persistence.active_project import current_project_id

    slow = node(TimeBoundedAgent(agent=Hangs(name="finance_agent"), budget_seconds=0.4), name="finance")
    workflow = Workflow(name="recorded", edges=[Edge(from_node=START, to_node=slow)])
    await _run(workflow)

    failures = [
        e
        for e in repo.list(repo_mod.EVENTS, AgentEvent, project_id=current_project_id())
        if e.type == EventType.TASK_FAILED
    ]
    assert failures, "a timeout left no trace for the UI to show"
    assert "ran out of time" in failures[-1].message


@pytest.mark.asyncio
async def test_the_runner_can_see_which_agents_timed_out(repo):
    """The run report has to be able to say the analysis was partial.

    This goes through a module registry rather than session state: an
    in-place write to ctx.session.state is dropped, because ADK only
    persists state carried on an event's state_delta. Verified on a live
    run, where the per-agent event fired but the run's blocking issues
    came back empty.
    """
    resilient.reset()
    slow = node(TimeBoundedAgent(agent=Hangs(name="finance_agent"), budget_seconds=0.4), name="finance")
    await _run(Workflow(name="registry", edges=[Edge(from_node=START, to_node=slow)]))

    assert resilient.timed_out_agents() == ["finance_agent"]


@pytest.mark.asyncio
async def test_a_previous_runs_timeouts_do_not_leak_into_the_next(repo):
    """Reset happens at the START of a run, so a crashed run cannot leave
    its timeouts attached to the next one's report."""
    resilient.reset()
    slow = node(TimeBoundedAgent(agent=Hangs(name="finance_agent"), budget_seconds=0.4), name="finance")
    await _run(Workflow(name="first", edges=[Edge(from_node=START, to_node=slow)]))
    assert resilient.timed_out_agents()

    resilient.reset()
    fast = node(TimeBoundedAgent(agent=Fast(name="quick"), budget_seconds=30), name="quick")
    await _run(Workflow(name="second", edges=[Edge(from_node=START, to_node=fast)]))

    assert resilient.timed_out_agents() == [], "a clean run inherited the previous run's failure"

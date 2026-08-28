"""Spike: prove the exact ADK Workflow graph API before building on it.

This is deliberately throwaway. It exists to answer questions that source
inspection alone could not settle, because everything in Prime AI's
orchestration layer depends on the answers:

  1. How are nodes wired into a Workflow (node(), Edge, START)?
  2. Does max_concurrency actually run fan-out nodes CONCURRENTLY, or
     just interleave them? (Proven by timing, not by assumption:
     two 1.5s nodes running truly in parallel finish in ~1.5s, not ~3s.)
  3. Can a Workflow be executed by Runner via `node=`?
  4. Does a JoinNode see the outputs of everything upstream of it?
  5. What does the event stream look like, so the SSE layer and the
     Agent Activity panel have something real to render?

Run:  .venv/Scripts/python.exe spikes/workflow_spike.py
"""

from __future__ import annotations

import asyncio
import time

from google.adk.runners import InMemoryRunner
from google.adk.workflow import Edge, JoinNode, START, Workflow, node
from google.genai import types

started_at = time.monotonic()
synthesis_runs = 0


def stamp(message: str) -> None:
    print(f"[{time.monotonic() - started_at:6.2f}s] {message}")


@node(name="creative_stub")
async def creative_stub() -> dict:
    """Stands in for the Creative Agent: slow enough that concurrency is
    measurable."""
    stamp("creative_stub  START")
    await asyncio.sleep(1.5)
    stamp("creative_stub  DONE")
    return {"characters": ["Marcus", "Elena"], "scenes": 47}


@node(name="production_stub")
async def production_stub() -> dict:
    """Stands in for the Production Agent."""
    stamp("production_stub START")
    await asyncio.sleep(1.5)
    stamp("production_stub DONE")
    return {"locations": ["Warehouse", "Waterfront"], "shoot_days": 24}


@node(name="synthesis_stub")
async def synthesis_stub() -> dict:
    """Stands in for the Studio Director's synthesis step. If the graph
    works, this runs ONCE, only after BOTH upstream nodes complete."""
    global synthesis_runs
    synthesis_runs += 1
    stamp(f"synthesis_stub  START (run #{synthesis_runs}, should be exactly 1)")
    await asyncio.sleep(0.2)
    stamp("synthesis_stub  DONE")
    return {"readiness": 0.82}


async def main() -> None:
    # A JoinNode is REQUIRED here, not decorative. Without it, wiring both
    # specialists directly to synthesis_stub makes synthesis run once per
    # inbound edge (verified: it ran twice, as synthesis_stub@1 and @2).
    # JoinNode sets _requires_all_predecessors=True, so it waits for every
    # upstream node and fires its successor exactly once with the
    # aggregated inputs.
    specialists_done = JoinNode(name="specialists_done")

    workflow = Workflow(
        name="prime_ai_spike",
        description="Fan-out to two specialists, join, then synthesize.",
        max_concurrency=4,
        edges=[
            Edge(from_node=START, to_node=creative_stub),
            Edge(from_node=START, to_node=production_stub),
            Edge(from_node=creative_stub, to_node=specialists_done),
            Edge(from_node=production_stub, to_node=specialists_done),
            Edge(from_node=specialists_done, to_node=synthesis_stub),
        ],
    )

    runner = InMemoryRunner(node=workflow, app_name="prime_ai_spike")
    await runner.session_service.create_session(
        app_name="prime_ai_spike", user_id="spike", session_id="spike"
    )

    stamp("workflow starting")
    # Measure the WORKFLOW, not the process. Timing from process start
    # includes ~1s of interpreter/import overhead, which is enough to make
    # a genuinely concurrent run look sequential.
    workflow_started = time.monotonic()
    event_count = 0
    async for event in runner.run_async(
        user_id="spike",
        session_id="spike",
        new_message=types.Content(role="user", parts=[types.Part(text="go")]),
    ):
        event_count += 1
        author = getattr(event, "author", None)
        node_info = getattr(event, "node_info", None)
        output = getattr(event, "output", None)
        stamp(f"  EVENT author={author} node={node_info} output={output}")

    workflow_elapsed = time.monotonic() - workflow_started
    stamp(f"workflow finished: {event_count} events in {workflow_elapsed:.2f}s of workflow time")

    print()
    # Two 1.5s nodes + a 0.2s synthesis. Sequential would be >= 3.2s;
    # concurrent should land near 1.7s. 2.6s is a generous middle.
    if workflow_elapsed < 2.6:
        print(f"VERDICT concurrency: CONCURRENT ({workflow_elapsed:.2f}s; sequential would be >=3.2s).")
    else:
        print(f"VERDICT concurrency: SEQUENTIAL ({workflow_elapsed:.2f}s >= 2.6s). Investigate.")

    if synthesis_runs == 1:
        print("VERDICT join: synthesis ran EXACTLY ONCE. JoinNode fixes the diamond fan-in.")
    else:
        print(f"VERDICT join: synthesis ran {synthesis_runs}x, expected 1. Fan-in still broken.")


if __name__ == "__main__":
    asyncio.run(main())

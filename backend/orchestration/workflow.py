"""The orchestration graph.

Shape:

    START -> director_planner
                  |
          +-------+-------+
          v               v
      creative        production        (concurrent, max_concurrency)
          |               |
          +-------+-------+
                  v
            specialists_done  (JoinNode)
                  v
          director_synthesis

The JoinNode is load-bearing, not cosmetic. The Phase 1 spike proved that
wiring both specialists straight into synthesis makes synthesis run once
PER INBOUND EDGE - it executed twice. That would double every Gemini Pro
synthesis call and could produce two conflicting assessments for one
objective. JoinNode waits for all predecessors and fires once, handing
downstream an output dict keyed by node name.
"""

from __future__ import annotations

from google.adk.workflow import Edge, JoinNode, START, Workflow, node

from agents.director import build_director_planner, build_director_synthesizer
from agents.specialists import (
    build_creative_agent,
    build_production_agent,
    build_research_agent,
)


def build_production_workflow() -> Workflow:
    """Builds a fresh graph. Not cached: agents hold model clients and the
    graph is cheap to construct, so a new one per objective avoids any
    cross-run state bleed."""
    planner = node(build_director_planner(), name="director_planner")
    creative = node(build_creative_agent(), name="creative")
    production = node(build_production_agent(), name="production")
    # Research reaches the live web, so it is the slowest specialist.
    # Running it alongside the others rather than after them keeps it off
    # the critical path.
    research = node(build_research_agent(), name="research")
    specialists_done = JoinNode(name="specialists_done")
    synthesis = node(build_director_synthesizer(), name="director_synthesis")

    return Workflow(
        name="prime_ai_production",
        description="Studio Director plans, specialists execute concurrently, Director synthesises.",
        # Specialists are independent of one another, so let them overlap.
        # This is the main lever keeping the demo inside a watchable
        # runtime as more specialists are added in later phases.
        max_concurrency=4,
        edges=[
            Edge(from_node=START, to_node=planner),
            Edge(from_node=planner, to_node=creative),
            Edge(from_node=planner, to_node=production),
            Edge(from_node=planner, to_node=research),
            Edge(from_node=creative, to_node=specialists_done),
            Edge(from_node=production, to_node=specialists_done),
            Edge(from_node=research, to_node=specialists_done),
            Edge(from_node=specialists_done, to_node=synthesis),
        ],
    )

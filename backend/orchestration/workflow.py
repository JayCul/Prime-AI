"""The orchestration graph.

Shape:

    START -> director_planner
                  |
                  v
            script_ingest          (no-op unless a new script was uploaded)
                  |
      +-----------+-----------+
      v           v           v
  creative    production   research    (concurrent)
      |           |           |
      +-----------+-----------+
                  v
           analysis_done  (JoinNode)
                  v
             scheduling            (needs scenes + constraints)
                  v
              finance              (needs the schedule to cost it)
                  v
          director_synthesis

Two things here are load-bearing rather than stylistic:

1. The JoinNode. The Phase 1 spike proved that wiring several nodes
   straight into one successor makes that successor run once PER INBOUND
   EDGE - it executed twice. That would double Gemini Pro synthesis calls
   and could produce conflicting assessments for a single objective.

2. Scheduling and Finance are SEQUENTIAL, not part of the parallel fan.
   Finance costs the schedule, so it cannot run alongside the agent that
   produces it. Ordering here is a real data dependency, not a
   preference.
"""

from __future__ import annotations

from google.adk.workflow import Edge, JoinNode, START, Workflow, node

from agents.director import build_director_planner, build_director_synthesizer
from agents.ingest import build_script_ingest_agent
from agents.specialists import (
    build_creative_agent,
    build_finance_agent,
    build_production_agent,
    build_research_agent,
    build_scheduling_agent,
)


def build_production_workflow() -> Workflow:
    """Builds a fresh graph. Not cached: agents hold model clients and the
    graph is cheap to construct, so a new one per objective avoids any
    cross-run state bleed."""
    planner = node(build_director_planner(), name="director_planner")
    ingest = node(build_script_ingest_agent(), name="script_ingest")
    creative = node(build_creative_agent(), name="creative")
    production = node(build_production_agent(), name="production")
    # Research reaches the live web, so it is the slowest specialist.
    # Running it alongside the others keeps it off the critical path.
    research = node(build_research_agent(), name="research")
    analysis_done = JoinNode(name="analysis_done")
    scheduling = node(build_scheduling_agent(), name="scheduling")
    finance = node(build_finance_agent(), name="finance")
    synthesis = node(build_director_synthesizer(), name="director_synthesis")

    return Workflow(
        name="prime_ai_production",
        description="Director plans, script is broken down, specialists analyse, schedule and budget follow, Director synthesises.",
        max_concurrency=4,
        edges=[
            Edge(from_node=START, to_node=planner),
            Edge(from_node=planner, to_node=ingest),
            Edge(from_node=ingest, to_node=creative),
            Edge(from_node=ingest, to_node=production),
            Edge(from_node=ingest, to_node=research),
            Edge(from_node=creative, to_node=analysis_done),
            Edge(from_node=production, to_node=analysis_done),
            Edge(from_node=research, to_node=analysis_done),
            Edge(from_node=analysis_done, to_node=scheduling),
            Edge(from_node=scheduling, to_node=finance),
            Edge(from_node=finance, to_node=synthesis),
        ],
    )

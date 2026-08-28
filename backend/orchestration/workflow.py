"""The orchestration graph.

Shape:

    START -> director_planner
                  |
                  v
            script_ingest          (fast no-op unless a script was uploaded)
                  |
      +-----------+-----------+
      v           v           v
  creative    production   research    (concurrent)
      |           |           |
      +-----------+-----------+
                  v
           analysis_done  (JoinNode)
                  v
             scheduling            (needs scenes + locations)
                  v
              finance              (needs the schedule to cost it)
                  v
          director_synthesis

Three things here are load-bearing rather than stylistic.

1. The JoinNode. The Phase 1 spike proved that wiring several nodes
   straight into one successor makes that successor run once PER INBOUND
   EDGE - it executed twice. That would double Gemini Pro synthesis calls
   and could produce conflicting assessments for a single objective.

2. Scheduling and Finance are SEQUENTIAL, not part of the parallel fan.
   Finance costs the schedule, so it cannot run alongside the agent that
   produces it. A real data dependency, not a preference.

3. PER-NODE TIMEOUTS. Measured on a real run: the Production agent hung
   and burned 364 of the 420 second run budget on its own, so Scheduling
   and Finance never executed at all. A whole-run ceiling alone is not
   enough - it detects the hang far too late and loses every downstream
   stage. Bounding each node means one stuck agent fails its own node and
   the graph continues, which is the difference between a degraded result
   and no result.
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

# Budgets per node, in seconds. Chosen from observed timings: a healthy
# specialist turn lands well under 90s, so these bound pathological runs
# without cutting off normal ones. They must sum to comfortably less than
# config.RUN_TIMEOUT_SECONDS along the critical path.
PLANNER_TIMEOUT = 90.0
INGEST_TIMEOUT = 150.0  # a feature screenplay is the largest single input
SPECIALIST_TIMEOUT = 120.0
SCHEDULING_TIMEOUT = 120.0
FINANCE_TIMEOUT = 120.0
SYNTHESIS_TIMEOUT = 120.0


def build_production_workflow() -> Workflow:
    """Builds a fresh graph. Not cached: agents hold model clients and the
    graph is cheap to construct, so a new one per objective avoids any
    cross-run state bleed."""
    planner = node(build_director_planner(), name="director_planner", timeout=PLANNER_TIMEOUT)
    ingest = node(build_script_ingest_agent(), name="script_ingest", timeout=INGEST_TIMEOUT)
    creative = node(build_creative_agent(), name="creative", timeout=SPECIALIST_TIMEOUT)
    production = node(build_production_agent(), name="production", timeout=SPECIALIST_TIMEOUT)
    # Research reaches the live web, so it is the slowest specialist.
    # Running it alongside the others keeps it off the critical path.
    research = node(build_research_agent(), name="research", timeout=SPECIALIST_TIMEOUT)
    analysis_done = JoinNode(name="analysis_done")
    scheduling = node(build_scheduling_agent(), name="scheduling", timeout=SCHEDULING_TIMEOUT)
    finance = node(build_finance_agent(), name="finance", timeout=FINANCE_TIMEOUT)
    synthesis = node(build_director_synthesizer(), name="director_synthesis", timeout=SYNTHESIS_TIMEOUT)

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


def build_recovery_workflow() -> Workflow:
    """The crisis-recovery graph.

        START -> scheduling -> finance -> recovery_director
                     ^
                     +-- continuity runs alongside scheduling

    Deliberately shorter than the full production graph. A crisis needs a
    re-plan, a re-cost and a recommendation, not a fresh screenplay
    analysis - the creative work has not changed, only the constraints
    around it. Keeping it short is also what makes the recovery legible
    in a live demo rather than a three-minute wait.

    Continuity runs in parallel because moving scenes between days can
    create contradictions, and that check should not delay the re-plan.
    """
    from agents.director import build_recovery_director
    from agents.specialists import build_continuity_agent

    scheduling = node(build_scheduling_agent(), name="scheduling", timeout=SCHEDULING_TIMEOUT)
    continuity = node(build_continuity_agent(), name="continuity", timeout=SPECIALIST_TIMEOUT)
    replan_done = JoinNode(name="replan_done")
    finance = node(build_finance_agent(), name="finance", timeout=FINANCE_TIMEOUT)
    recovery = node(build_recovery_director(), name="recovery_director", timeout=SYNTHESIS_TIMEOUT)

    return Workflow(
        name="prime_ai_recovery",
        description="Re-plan the schedule, re-cost it, check continuity, and recommend a decision.",
        max_concurrency=3,
        edges=[
            Edge(from_node=START, to_node=scheduling),
            Edge(from_node=START, to_node=continuity),
            Edge(from_node=scheduling, to_node=replan_done),
            Edge(from_node=continuity, to_node=replan_done),
            Edge(from_node=replan_done, to_node=finance),
            Edge(from_node=finance, to_node=recovery),
        ],
    )

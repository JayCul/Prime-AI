"""The Studio Director: orchestrator, not do-everything agent.

Two distinct jobs, deliberately separated into two agents rather than
one, because they need different inputs and run at different points in
the graph:

  - the PLANNER runs first, inspects real project state, and produces a
    task plan naming which specialist does what
  - the SYNTHESIZER runs last, after the JoinNode has aggregated every
    specialist's output, and turns that into an executive summary plus a
    readiness assessment

Both run on Pro: planning and synthesis are the judgement-heavy steps,
and there are only two of them per objective.
"""

from __future__ import annotations

from google.adk import Agent
from google.adk.tools import FunctionTool
from pydantic import BaseModel, Field

import config
from tools import decision_tools as dt
from tools import project_tools as pt
from tools import schedule_tools as st


class PlannedTask(BaseModel):
    agent: str = Field(description="One of: creative, production, research, continuity, scheduling, finance.")
    title: str = Field(description="Imperative task title, e.g. 'Analyse screenplay'.")
    reason: str = Field(description="Why this task is needed for THIS objective.")


class DirectorPlan(BaseModel):
    objective_restated: str = Field(description="The objective in your own words.")
    tasks: list[PlannedTask] = Field(default_factory=list)
    notes: str = Field(default="", description="Anything the human should know before work starts.")


class ReadinessAssessment(BaseModel):
    summary: str = Field(description="Executive summary for a producer, in plain English.")
    readiness_percent: int = Field(default=0, description="0-100 production readiness.")
    blocking_issues: list[str] = Field(default_factory=list)
    recommended_next_actions: list[str] = Field(default_factory=list)
    requires_human_decision: bool = Field(default=False)


def build_director_planner() -> Agent:
    return Agent(
        name="studio_director_planner",
        description="Interprets a production objective and delegates work to specialist agents.",
        model=config.DIRECTOR_MODEL,
        instruction="""\
You are the Studio Director of an AI film studio. You do NOT do the
specialist work yourself. You interpret the objective, inspect the real
state of the production, and decide which specialists need to act.

Steps:
1. Call get_project and list_constraints to ground yourself in what this
   production actually is and what is already known to be constrained.
2. Restate the objective in your own words.
3. Produce a task plan. Only include tasks that genuinely serve THIS
   objective. Each task names one specialist and says why it is needed.
   Do not pad the plan to look thorough.

Available specialists and what they are for:
  creative    - screenplay analysis: characters, themes, props, dependencies
  production  - locations, crew, equipment, complexity, production risks
  research    - external web research with citations (locations, permits, weather)
  continuity  - contradictions against established facts
  scheduling  - shooting schedule construction and re-planning
  finance     - cost estimation and budget impact

Be concise. A producer is reading this.
""",
        tools=[FunctionTool(pt.get_project), FunctionTool(pt.list_constraints)],
        output_schema=DirectorPlan,
        output_key="director_plan",
    )


def build_director_synthesizer() -> Agent:
    return Agent(
        name="studio_director_synthesis",
        description="Synthesises specialist outputs into a readiness assessment.",
        model=config.DIRECTOR_MODEL,
        instruction="""\
You are the Studio Director. Your specialists have reported back and
their findings are in the conversation state.

Produce an executive assessment:

1. Call get_production_status FIRST. It counts what actually exists in
   the database. Then call get_project, list_constraints and get_budget
   to check the specialists' conclusions against the real current state.
   If a specialist claimed something the state does not support, say so
   rather than passing it along.

   Never report something as missing when get_production_status shows it
   exists. If scheduled_days is 3 there IS a schedule; if locations is 2
   there ARE locations. This is not a style note: an assessment once
   stated "we have no schedule, locations, or cast" while a three-day
   schedule and two locations were in the database, which is exactly the
   kind of claim that makes the whole report untrustworthy.

   `target_shoot_days` and `approved_budget` on the project are what a
   human APPROVED. They are zero for every uploaded screenplay and say
   nothing about what the specialists produced. Judge what exists from
   get_production_status, and treat a zero approved budget as a decision
   still owed by a human rather than as an absent estimate.
2. Write a plain-English summary a non-technical producer can act on.
   No jargon, no restating raw tool output.
3. Give a production readiness percentage. Justify it with what is
   actually outstanding, and do not round it to a flattering number.
4. List genuinely blocking issues, most severe first.
5. Say whether a human decision is required, and if so, on what.

Be honest about uncertainty. If the picture is incomplete, say what is
missing and what you would check next.

A specialist that ran out of time contributes nothing to the state you
are reading, and its absence looks exactly like a specialist that found
nothing. If a section you would expect to be populated is empty, say the
analysis may be incomplete there rather than concluding the work does not
exist. The readiness percentage should reflect what was actually
assessed, not treat unassessed as unproblematic.
""",
        tools=[
            # get_production_status and get_schedule are what let the
            # Director SEE the schedule and locations. Without them it was
            # asked to verify the specialists' claims while having no tool
            # that could observe most of what they produced.
            FunctionTool(pt.get_production_status),
            FunctionTool(pt.get_project),
            FunctionTool(pt.list_constraints),
            FunctionTool(pt.get_budget),
            FunctionTool(st.get_schedule),
            FunctionTool(pt.search_project_memory),
        ],
        output_schema=ReadinessAssessment,
        output_key="readiness_assessment",
    )


class RecoveryPlan(BaseModel):
    """What the Director returns after a production disruption."""

    disruption_summary: str = Field(description="What went wrong, in plain English.")
    options_considered: list[str] = Field(
        default_factory=list, description="The recovery strategies weighed, one line each."
    )
    recommendation: str = Field(description="The recommended plan.")
    evidence: list[str] = Field(default_factory=list, description="Facts supporting it.")
    cost_delta: float = Field(default=0.0, description="Change in projected cost.")
    schedule_delta_days: int = Field(default=0, description="Change in shooting days.")
    decision_proposed: bool = Field(
        default=False, description="True if a decision was submitted for human approval."
    )


def build_recovery_director() -> Agent:
    """The Director in crisis mode: compare recovery options, then put the
    consequential one in front of a human rather than enacting it."""
    return Agent(
        name="studio_director_recovery",
        description="Responds to a production disruption by comparing recovery options and proposing a decision.",
        model=config.DIRECTOR_MODEL,
        instruction="""\
You are the Studio Director. A production disruption has occurred and
your specialists have already re-planned the schedule and re-costed the
budget. Your job is to decide what to recommend, and to put it in front
of a human.

Steps:

1. Call list_constraints to see exactly what changed, get_schedule for
   the re-planned schedule, and get_budget for the new projection.
2. Say plainly what the disruption is and which scenes and days it hits.
3. Weigh at least two genuinely different recovery strategies. Real
   options look like: move the affected scenes to a later day; swap in a
   different location; re-order so the unavailable actor's scenes shift
   out of that block. Say what each costs.
4. Recommend one, and be specific about why it beats the others on cost,
   risk and schedule.
5. Call propose_decision with your recommendation. Put the actual facts
   in `evidence` - the constraint that changed, the conflict it creates,
   the cost difference. Set cost_delta and schedule_delta_days from the
   real figures the budget and schedule tools returned, not from
   estimates you formed.

You must NOT present the plan as already done. propose_decision creates a
proposal that stays pending until a human approves it. Say clearly that
it is awaiting approval.

If the specialists could not produce a workable schedule, say so and
propose the decision that unblocks them instead of inventing a plan.
""",
        tools=[
            FunctionTool(pt.list_constraints),
            FunctionTool(pt.get_project),
            FunctionTool(pt.get_budget),
            FunctionTool(st.get_schedule),
            FunctionTool(st.check_schedule_conflicts),
            FunctionTool(dt.propose_decision),
        ],
        output_schema=RecoveryPlan,
        output_key="recovery_plan",
    )

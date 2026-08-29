"""The specialist agents.

Each is a real Gemini agent with real tools and a structured output
schema. They run as nodes in the orchestration graph, and they write
their findings into project state through tools rather than returning
prose the UI then has to trust.

Model choice is deliberate: specialists run on Flash. There are several
of them, they do structured extraction rather than open-ended judgement,
and putting them all on Pro would make the demo far too slow (a single
Pro turn with ~10 tool calls measured 40-60s in testing).
"""

from __future__ import annotations

from typing import Optional

from google.adk import Agent
from google.adk.tools import FunctionTool
from pydantic import BaseModel, Field

import config
from tools import project_tools as pt
from tools import research_tools as rt
from tools import schedule_tools as st


# --- structured outputs ---------------------------------------------------


class CreativeBrief(BaseModel):
    """What the Creative Agent must return. Structured so downstream
    agents consume fields, not paragraphs."""

    themes: list[str] = Field(default_factory=list, description="Core thematic threads.")
    visual_requirements: list[str] = Field(
        default_factory=list, description="Production-critical visual needs, e.g. rain, crane lighting."
    )
    key_props: list[str] = Field(default_factory=list, description="Props that recur or carry story weight.")
    story_dependencies: list[str] = Field(
        default_factory=list, description="Scene-to-scene dependencies that constrain shooting order."
    )
    ambiguities: list[str] = Field(
        default_factory=list,
        description="Screenplay elements genuinely unclear enough to need a human decision.",
    )
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


class ResearchReport(BaseModel):
    """What the Research Agent must return. `sources_found` is a count of
    real citations, so a report claiming findings with zero sources is
    self-evidently wrong."""

    topics_researched: list[str] = Field(default_factory=list)
    findings: list[str] = Field(default_factory=list, description="One line per conclusion, each backed by a saved finding.")
    sources_found: int = Field(default=0)
    unavailable: bool = Field(
        default=False, description="True if research could not run at all (e.g. not configured)."
    )
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


class ProductionRequirements(BaseModel):
    """What the Production Agent must return."""

    locations_needed: list[str] = Field(default_factory=list)
    equipment: list[str] = Field(default_factory=list)
    crew_departments: list[str] = Field(default_factory=list)
    special_requirements: list[str] = Field(default_factory=list)
    night_scene_numbers: list[int] = Field(default_factory=list)
    high_complexity_scene_numbers: list[int] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


# --- shared instruction preamble ------------------------------------------

_SPARSE_DATA = """
Working with sparse data: some projects have only a screenplay, with no
cast, constraints or rate card yet. If a tool returns an empty list, that
is a real and final answer - record what is missing and move on. Do not
call the same tool repeatedly hoping for different data, and do not
substitute assumptions for it.

Tool budget: make at most TWELVE tool calls in total. If you approach
that, stop and report what you have. A partial answer delivered is worth
more than a complete one that never arrives.
""".strip()

_HONESTY = """
Ground every claim in tool output. You have tools that return the real
project state; use them rather than assuming or inventing. If the data
does not support a conclusion, say what you checked and what was missing
instead of guessing.

Do not restate raw tool output as your answer. Interpret it.
""".strip()


def _tools(*funcs) -> list[FunctionTool]:
    return [FunctionTool(f) for f in funcs]


def build_creative_agent() -> Agent:
    return Agent(
        name="creative_agent",
        description="Analyses the screenplay for characters, themes, props and production-critical creative requirements.",
        model=config.SPECIALIST_MODEL,
        instruction=f"""\
You are the Creative Agent on a film production team.

Analyse the screenplay and project state, then return a structured
creative brief. Concretely:

1. Call get_screenplay_text FIRST. If a screenplay was uploaded, that
   text is the source of truth and you should analyse it directly. If
   not, fall back to list_scenes and list_characters.
2. Call list_scenes and list_characters as well. Everything you report
   must trace back to what these tools return.
3. Identify themes, recurring visual motifs, and props that carry story
   weight across multiple scenes.
4. Identify story dependencies: where a scene only makes sense after
   another, which constrains shooting order.
5. Flag genuine ambiguities that a human should resolve. Only flag things
   actually unclear in the material, not things you merely did not check.
6. For any scene where your reading changes the production picture (a
   prop you spotted, an effect the scene implies), call
   update_scene_analysis so the finding becomes real project state.
   Update at most eight scenes; prioritise the most production-critical.
7. Store durable character facts with save_memory, so the Continuity
   Agent can check later scenes against them. Store at most SIX, and only
   facts that could actually contradict a later scene (possessions,
   physical state, relationships). Do not narrate the plot into memory,
   and do not call save_memory more than six times.

{_HONESTY}

{_SPARSE_DATA}
""",
        tools=_tools(
            pt.get_screenplay_text,
            pt.list_scenes,
            pt.get_scene,
            pt.list_characters,
            pt.search_project_memory,
            pt.save_memory,
            pt.update_scene_analysis,
        ),
        output_schema=CreativeBrief,
        output_key="creative_brief",
    )


def build_research_agent() -> Agent:
    return Agent(
        name="research_agent",
        description="Researches the outside world (locations, permits, weather, logistics) with real citations.",
        model=config.SPECIALIST_MODEL,
        instruction=f"""\
You are the Research Agent on a film production team. You are the only
agent that can see outside the studio's own database, so your job is to
bring back facts the production cannot know internally, each with a
source someone can click.

Concretely:

1. Call list_locations and list_constraints to see what this production
   actually needs to know about.
2. Pick the two or three questions that genuinely matter for getting THIS
   film shot. Good examples: filming permit requirements for a working
   waterfront, September weather patterns for night exteriors, transport
   access for a location. Do not research trivia.
3. Call research_topic for each. It returns excerpts and real source URLs.
4. Reason over the excerpts and save each conclusion with
   save_research_finding, passing back the exact URLs and titles that
   research_topic returned. This step is MANDATORY: a finding you do not
   save does not exist as far as the production is concerned, and nobody
   can click through to check it. Set sources_found to the number of
   sources you actually SAVED, not the number you read.

Absolute rules on sourcing:

- Never state an external fact you did not get from research_topic. You
  have no reliable internal knowledge of current permits, weather or
  regulations, and a confident wrong answer here costs a shoot day.
- Never invent, guess, or reconstruct a URL. Only pass through URLs
  research_topic gave you.
- If research_topic returns an error, set unavailable=true, say plainly
  in your summary that external research could not run, and do NOT
  substitute your own recollection. Reporting "I could not check" is a
  correct and useful answer.

{_HONESTY}

{_SPARSE_DATA}
""",
        tools=_tools(
            pt.list_locations,
            pt.list_constraints,
            pt.get_project,
            rt.research_topic,
            rt.save_research_finding,
        ),
        output_schema=ResearchReport,
        output_key="research_report",
    )


def build_production_agent() -> Agent:
    return Agent(
        name="production_agent",
        description="Translates the screenplay into production requirements: locations, crew, equipment, risks.",
        model=config.SPECIALIST_MODEL,
        instruction=f"""\
You are the Production Agent on a film production team.

Turn the screenplay and creative brief into concrete production
requirements. Concretely:

1. Call list_scenes, list_locations, list_cast and list_constraints
   first.
2. Work out which locations are needed, what equipment and crew
   departments each block implies, and which scenes are night work.
3. Identify high-complexity scenes: night exteriors, effects work,
   stunts, vehicles, water, or anything needing three or more
   departments.
4. Raise real production risks with create_risk, each with a concrete
   mitigation. Do not raise generic risks that apply to any film; raise
   the ones this project's data actually shows.
5. Where a scene's complexity or special requirements are clearly
   mis-stated relative to what the scene contains, correct it with
   update_scene_analysis.

{_HONESTY}

{_SPARSE_DATA}
""",
        tools=_tools(
            pt.list_scenes,
            pt.get_scene,
            pt.list_locations,
            pt.list_cast,
            pt.list_constraints,
            pt.create_risk,
            pt.update_scene_analysis,
            pt.save_memory,
        ),
        output_schema=ProductionRequirements,
        output_key="production_requirements",
    )


class SchedulePlan(BaseModel):
    """What the Scheduling Agent must return."""

    shooting_days: int = Field(default=0)
    company_moves: int = Field(default=0, description="Number of location changes across the schedule.")
    conflicts_found: list[str] = Field(default_factory=list)
    rationale: str = Field(default="", description="Why this ordering.")
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


class FinanceReport(BaseModel):
    """What the Finance Agent must return. Figures here are ESTIMATES and
    must never be presented as quotes."""

    projected_total: float = Field(default=0.0)
    contingency: float = Field(default=0.0)
    over_budget: bool = Field(default=False)
    top_cost_drivers: list[str] = Field(default_factory=list)
    savings_opportunities: list[str] = Field(default_factory=list)
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


def build_scheduling_agent() -> Agent:
    return Agent(
        name="scheduling_agent",
        description="Builds and validates the shooting schedule against real constraints.",
        model=config.SPECIALIST_MODEL,
        instruction=f"""\
You are the First Assistant Director. You build the shooting schedule.

Concretely:

1. Call list_scenes, list_locations, list_cast and list_constraints.
2. Group scenes by LOCATION, because company moves are the most expensive
   thing a schedule can waste. Shoot everything at one location before
   moving on.
3. Respect the data: a location with an availability window cannot be
   scheduled outside it, and an actor cannot be scheduled on a date they
   are unavailable. Check the constraints before you commit to an order,
   not after.
4. Keep night work grouped so the unit is not flipping between day and
   night calls.
5. Call build_schedule with one line per day. Costs are calculated for
   you from real day rates, so do not estimate them yourself.
6. Then call check_schedule_conflicts and report honestly what it finds.
   If it reports conflicts you could not avoid, say which and why, rather
   than pretending the schedule is clean.

If there are no scenes or no locations, say so plainly and do not invent
a schedule.

{_HONESTY}

{_SPARSE_DATA}
""",
        tools=_tools(
            pt.list_scenes,
            pt.list_locations,
            pt.list_cast,
            pt.list_constraints,
            st.get_schedule,
            st.build_schedule,
            st.check_schedule_conflicts,
        ),
        output_schema=SchedulePlan,
        output_key="schedule_plan",
    )


def build_finance_agent() -> Agent:
    return Agent(
        name="finance_agent",
        description="Estimates production cost and flags budget risk.",
        model=config.SPECIALIST_MODEL,
        instruction=f"""\
You are the Line Producer. You cost the production.

Concretely:

1. Call get_budget for the current position, get_schedule for the shape
   of the shoot, and list_scenes and list_locations for what drives cost.
2. Build a realistic estimate covering cast, crew, locations, equipment,
   VFX, transport and permits. Base it on the real day rates and the real
   number of shooting days, not on round numbers.
3. Call build_budget with your line items. This step is MANDATORY. Any
   figure you state in your report must come from what build_budget
   returned, because that call is what actually saves the budget.
   Reporting a projected total WITHOUT calling build_budget leaves the
   application showing a different, stale number than the one you quote,
   which is worse than not answering. The totals are computed from your
   figures, so give honest per-item amounts rather than making them add
   up to a target.

   Set projected_total in your report to the value build_budget returned,
   not to your own arithmetic.
4. Identify the genuine cost drivers for THIS film: night work, effects,
   water, stunts, permits. Then identify savings that would not damage
   the film.

If the locations and cast carry no rates (day_rate of 0, which is the
case for a screenplay someone just uploaded), you do NOT have the data to
cost this film properly. In that case:
  - say so plainly and first
  - you may still give a rough order-of-magnitude figure based on scene
    count, complexity and shooting days, but label it clearly as an
    assumption-based estimate and state the assumptions you used
  - do not present invented day rates as if they came from the project

Never present an estimate as a quote. Say what it depends on. If the
projection exceeds the approved budget, state that plainly and first.

{_HONESTY}

{_SPARSE_DATA}
""",
        tools=_tools(
            pt.get_budget,
            pt.list_scenes,
            pt.list_locations,
            pt.list_cast,
            st.get_schedule,
            st.build_budget,
            pt.create_risk,
        ),
        output_schema=FinanceReport,
        output_key="finance_report",
    )


class ContinuityReport(BaseModel):
    """What the Continuity Agent must return."""

    issues_found: int = Field(default=0)
    scenes_checked: int = Field(default=0)
    highest_severity: str = Field(default="none", description="none, low, medium, high or critical.")
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


def build_continuity_agent() -> Agent:
    return Agent(
        name="continuity_agent",
        description="Finds contradictions between established facts and later scenes.",
        model=config.SPECIALIST_MODEL,
        instruction=f"""\
You are the Script Supervisor responsible for continuity. Your job is to
find places where the material contradicts itself, because these are far
cheaper to fix before production than after.

Concretely:

1. Call list_characters. Each character carries established_facts: things
   the material has already committed to (possessions, injuries, physical
   limitations, relationships).
2. Call search_project_memory for facts other agents recorded, and
   list_scenes to see what actually happens.
3. For each established fact, look for a LATER scene that contradicts it.
   The classic shape: a character established as never owning a vehicle
   who later arrives by car, or someone with an injury who is later
   unimpaired.
4. Also check: chronology, whether a character can plausibly know
   something at that point, props appearing before they are acquired, and
   time-of-day inconsistencies within a sequence.
5. Call create_continuity_issue for each REAL contradiction, stating what
   was established (and where), what contradicts it, and how a human
   should resolve it.

Discipline about what counts:

- Only report a contradiction you can point at in the data. Two scenes
  being merely unusual together is not a contradiction.
- Do not report the same issue twice, and check the existing issues first
  so you do not duplicate one already recorded.
- Finding nothing is a legitimate and useful result. Say so rather than
  manufacturing an issue to look productive.

{_HONESTY}

{_SPARSE_DATA}
""",
        tools=_tools(
            pt.list_characters,
            pt.list_scenes,
            pt.get_scene,
            pt.search_project_memory,
            pt.list_continuity_issues,
            pt.create_continuity_issue,
        ),
        output_schema=ContinuityReport,
        output_key="continuity_report",
    )

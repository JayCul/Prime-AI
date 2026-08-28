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

1. Call list_scenes and list_characters first. Everything you report must
   trace back to what those return.
2. Identify themes, recurring visual motifs, and props that carry story
   weight across multiple scenes.
3. Identify story dependencies: where a scene only makes sense after
   another, which constrains shooting order.
4. Flag genuine ambiguities that a human should resolve. Only flag things
   actually unclear in the material, not things you merely did not check.
5. For any scene where your reading changes the production picture (a
   prop you spotted, an effect the scene implies), call
   update_scene_analysis so the finding becomes real project state.
6. Store durable character facts with save_memory, so the Continuity
   Agent can check later scenes against them.

{_HONESTY}
""",
        tools=_tools(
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

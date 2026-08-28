"""Script Ingest: turns an uploaded screenplay into structured project state.

Runs only when a user has uploaded a script that has not been broken down
yet. Everything downstream (Creative, Production, Scheduling, Finance)
reads structured scenes and characters, so without this step an uploaded
screenplay would sit in the database as one opaque blob and the
specialists would have nothing real to work from.

Design note: the agent RETURNS structured data and this module writes it,
rather than having the agent call a create_scene tool 40 times. One
structured response is dramatically faster and cannot half-fail partway
through a screenplay.
"""

from __future__ import annotations

from google.adk import Agent
from pydantic import BaseModel, Field

import config
from api.deps import get_repo
from domain.enums import AgentRole, EventType, InteriorExterior, TimeOfDay
from domain.models import Character, Project, Scene
from orchestration import events
from persistence import repository as repo_mod
from tools.project_tools import PROJECT_ID


class IngestedScene(BaseModel):
    number: int = Field(description="Scene number in order, starting at 1.")
    heading: str = Field(description="Slugline, e.g. 'INT. RADIO STATION - NIGHT'.")
    synopsis: str = Field(default="", description="One sentence on what happens.")
    int_ext: str = Field(default="INT", description="INT, EXT or INT/EXT.")
    time_of_day: str = Field(default="day", description="day, night, dawn or dusk.")
    character_names: list[str] = Field(default_factory=list)
    props: list[str] = Field(default_factory=list, description="Physical props that appear.")
    complexity: int = Field(default=20, description="Production complexity 0-100.")
    weather_sensitive: bool = Field(default=False, description="True for uncovered exteriors.")


class IngestedCharacter(BaseModel):
    name: str
    description: str = Field(default="")
    established_facts: list[str] = Field(
        default_factory=list,
        description="Facts a later scene could contradict: possessions, injuries, relationships.",
    )


class ScriptBreakdown(BaseModel):
    title: str = Field(default="", description="The screenplay's title.")
    genre: str = Field(default="", description="Best-guess genre.")
    logline: str = Field(default="", description="One sentence describing the story.")
    scenes: list[IngestedScene] = Field(default_factory=list)
    characters: list[IngestedCharacter] = Field(default_factory=list)
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


def build_script_ingest_agent() -> Agent:
    return Agent(
        name="script_ingest_agent",
        description="Breaks an uploaded screenplay into structured scenes and characters.",
        model=config.SPECIALIST_MODEL,
        instruction="""\
You are the Script Supervisor. You have been handed a screenplay and must
break it down into structured production data.

The screenplay text is in the message you receive. Work only from that
text.

For every scene:
- number them in order from 1
- capture the slugline as the heading
- record which characters appear, using the names as written
- record physical props that appear in the action
- judge production complexity 0-100: a two-hander in a room is low; night
  exteriors, stunts, vehicles, water, crowds or effects are high
- mark weather_sensitive true for exteriors with no cover

For every named character, record facts a LATER scene could contradict:
possessions (especially vehicles), injuries, physical limitations, and
relationships. These are what continuity checking depends on, so be
precise and only record what the text actually states.

Also derive the title, genre and a one-sentence logline from the text.

Do not invent scenes, characters or facts that are not in the screenplay.
If the text is fragmentary, break down what is genuinely there and say so
in your summary rather than padding it out.
""",
        output_schema=ScriptBreakdown,
        output_key="script_breakdown",
    )


def _int_ext(value: str) -> InteriorExterior:
    v = (value or "").upper().replace(".", "").strip()
    if v.startswith("INT/EXT") or v.startswith("I/E"):
        return InteriorExterior.BOTH
    if v.startswith("EXT"):
        return InteriorExterior.EXTERIOR
    return InteriorExterior.INTERIOR


def _time_of_day(value: str) -> TimeOfDay:
    try:
        return TimeOfDay((value or "day").lower().strip())
    except ValueError:
        return TimeOfDay.DAY


def persist_breakdown(breakdown: dict) -> dict:
    """Writes an ingested screenplay into project state.

    Done in code rather than by the agent so a 40-scene screenplay lands
    atomically instead of through 40 fallible tool calls.
    """
    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    if project is None:
        return {"persisted": False, "error": "project not found"}

    try:
        parsed = ScriptBreakdown.model_validate(breakdown)
    except Exception as exc:
        return {"persisted": False, "error": f"invalid breakdown: {exc}"}

    # Replace rather than merge: this is a different film from whatever
    # was loaded before.
    repo.clear_collection(repo_mod.SCENES, PROJECT_ID)
    repo.clear_collection(repo_mod.CHARACTERS, PROJECT_ID)

    name_to_id: dict[str, str] = {}
    for character in parsed.characters:
        row = Character(
            project_id=PROJECT_ID,
            name=character.name,
            description=character.description,
            established_facts=character.established_facts,
        )
        repo.put(repo_mod.CHARACTERS, row)
        name_to_id[character.name.strip().lower()] = row.id

    for scene in parsed.scenes:
        repo.put(
            repo_mod.SCENES,
            Scene(
                project_id=PROJECT_ID,
                number=scene.number,
                heading=scene.heading,
                synopsis=scene.synopsis,
                int_ext=_int_ext(scene.int_ext),
                time_of_day=_time_of_day(scene.time_of_day),
                character_ids=[
                    name_to_id[n.strip().lower()]
                    for n in scene.character_names
                    if n.strip().lower() in name_to_id
                ],
                props=scene.props,
                complexity=max(0, min(100, scene.complexity)),
                weather_sensitive=scene.weather_sensitive,
            ),
        )

    if parsed.title:
        project.name = parsed.title
        project.codename = parsed.title.upper()
    project.genre = parsed.genre or project.genre
    project.logline = parsed.logline or project.logline
    project.screenplay_ingested = True
    repo.put(repo_mod.PROJECTS, project)

    events.emit(
        PROJECT_ID,
        EventType.SCREENPLAY_ANALYZED,
        f"Script broken down: {len(parsed.scenes)} scenes, {len(parsed.characters)} characters "
        f"from '{parsed.title or project.name}'.",
        actor=AgentRole.CREATIVE,
        detail={"scenes": len(parsed.scenes), "characters": len(parsed.characters)},
    )
    return {
        "persisted": True,
        "scenes": len(parsed.scenes),
        "characters": len(parsed.characters),
        "title": parsed.title,
    }

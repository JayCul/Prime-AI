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

from persistence.active_project import current_project_id
from google.adk import Agent
from google.adk.tools import FunctionTool
from pydantic import BaseModel, Field

import config
from api.deps import get_repo
from domain.enums import AgentRole, EventType, InteriorExterior, TimeOfDay
from domain.models import Character, Location, Project, Scene
from orchestration import events
from persistence import repository as repo_mod
from tools import project_tools as pt


class IngestedScene(BaseModel):
    number: int = Field(description="Scene number in order, starting at 1.")
    heading: str = Field(description="Slugline, e.g. 'INT. RADIO STATION - NIGHT'.")
    synopsis: str = Field(default="", description="One sentence on what happens.")
    int_ext: str = Field(default="INT", description="INT, EXT or INT/EXT.")
    time_of_day: str = Field(default="day", description="day, night, dawn or dusk.")
    character_names: list[str] = Field(default_factory=list)
    location_name: str = Field(
        default="", description="Which location from the locations list this scene shoots at."
    )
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


class IngestedLocation(BaseModel):
    name: str = Field(description="Filming location, e.g. 'Radio Station'.")
    description: str = Field(default="")
    is_interior: bool = Field(default=True)


class ScriptBreakdown(BaseModel):
    title: str = Field(default="", description="The screenplay's title.")
    genre: str = Field(default="", description="Best-guess genre.")
    logline: str = Field(default="", description="One sentence describing the story.")
    locations: list[IngestedLocation] = Field(
        default_factory=list,
        description="Distinct filming locations. Merge sub-areas of one place into a single location.",
    )
    scenes: list[IngestedScene] = Field(default_factory=list)
    characters: list[IngestedCharacter] = Field(default_factory=list)
    summary: str = Field(default="", description="Two sentences for the Studio Director.")


def build_script_ingest_agent() -> Agent:
    return Agent(
        name="script_ingest_agent",
        description="Breaks an uploaded screenplay into structured scenes and characters.",
        model=config.SPECIALIST_MODEL,
        tools=[FunctionTool(pt.get_screenplay_text)],
        instruction="""\
You are the Script Supervisor. Your job is to break an uploaded
screenplay down into structured production data.

FIRST, call get_screenplay_text. That tool returns the uploaded
screenplay; the message you receive is the production objective, NOT the
script, so you cannot do this job without calling it.

If get_screenplay_text reports has_screenplay=false, then no script was
uploaded. Return empty scenes and characters and say so in your summary.
Do not invent a screenplay.

Otherwise work only from the text that tool returned.

For every scene:
- number them in order from 1
- capture the slugline as the heading
- record which characters appear, using the names as written
- record physical props that appear in the action
- judge production complexity 0-100: a two-hander in a room is low; night
  exteriors, stunts, vehicles, water, crowds or effects are high
- mark weather_sensitive true for exteriors with no cover

List the distinct filming LOCATIONS. Scene headings name them, so
"INT. RADIO STATION - NIGHT" is the location "Radio Station". Merge
sub-areas of the same place into one location: "INT. LIGHTHOUSE - LAMP
ROOM" and "EXT. LIGHTHOUSE" are both the location "Lighthouse", because
a schedule groups by the place the unit travels to. Set each scene's
location_name to match.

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


def _location_from_heading(heading: str) -> str:
    """Pulls the place out of a slugline.

    "INT. RADIO STATION - NIGHT" -> "Radio Station"
    "EXT. LIGHTHOUSE - LAMP ROOM - DAY" -> "Lighthouse"

    Used only as a fallback when the agent did not supply locations, so
    scheduling is never blocked purely because that field came back
    empty.
    """
    text = (heading or "").strip()
    for prefix in ("INT./EXT.", "INT/EXT.", "I/E.", "INT.", "EXT.", "INT ", "EXT "):
        if text.upper().startswith(prefix):
            text = text[len(prefix):]
            break
    # Everything before the first dash is the place; later segments are
    # sub-areas or the time of day.
    place = text.split(" - ")[0].split(" -")[0].strip(" .-")
    return place.title() if place else ""


def persist_breakdown(breakdown: dict) -> dict:
    """Writes an ingested screenplay into project state.

    Done in code rather than by the agent so a 40-scene screenplay lands
    atomically instead of through 40 fallible tool calls.
    """
    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, current_project_id(), Project)
    if project is None:
        return {"persisted": False, "error": "project not found"}

    try:
        parsed = ScriptBreakdown.model_validate(breakdown)
    except Exception as exc:
        return {"persisted": False, "error": f"invalid breakdown: {exc}"}

    # Replace rather than merge: this is a different film from whatever
    # was loaded before.
    repo.clear_collection(repo_mod.SCENES, current_project_id())
    repo.clear_collection(repo_mod.CHARACTERS, current_project_id())
    repo.clear_collection(repo_mod.LOCATIONS, current_project_id())

    name_to_id: dict[str, str] = {}
    for character in parsed.characters:
        row = Character(
            project_id=current_project_id(),
            name=character.name,
            description=character.description,
            established_facts=character.established_facts,
        )
        repo.put(repo_mod.CHARACTERS, row)
        name_to_id[character.name.strip().lower()] = row.id

    # Locations. Without these the Scheduling agent has nothing to group
    # by and correctly refuses to build a schedule, which made an
    # uploaded script useless past the analysis stage.
    location_to_id: dict[str, str] = {}
    for loc in parsed.locations:
        key = loc.name.strip().lower()
        if not key or key in location_to_id:
            continue
        row = Location(
            project_id=current_project_id(),
            name=loc.name.strip(),
            description=loc.description,
            # Rates are unknown for an uploaded script; left at zero
            # rather than invented, and the Finance agent is told to say
            # so instead of costing against made-up numbers.
            day_rate=0.0,
        )
        repo.put(repo_mod.LOCATIONS, row)
        location_to_id[key] = row.id

    if not location_to_id:
        # Fallback: derive from the sluglines themselves.
        for scene in parsed.scenes:
            name = _location_from_heading(scene.heading)
            key = name.lower()
            if not name or key in location_to_id:
                continue
            row = Location(project_id=current_project_id(), name=name, day_rate=0.0)
            repo.put(repo_mod.LOCATIONS, row)
            location_to_id[key] = row.id

    for scene in parsed.scenes:
        scene_loc = (scene.location_name or "").strip().lower()
        if scene_loc not in location_to_id:
            scene_loc = _location_from_heading(scene.heading).lower()

        repo.put(
            repo_mod.SCENES,
            Scene(
                project_id=current_project_id(),
                number=scene.number,
                heading=scene.heading,
                synopsis=scene.synopsis,
                int_ext=_int_ext(scene.int_ext),
                time_of_day=_time_of_day(scene.time_of_day),
                location_id=location_to_id.get(scene_loc),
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

    # Guard against a model returning the literal string "null" or an
    # empty value: observed once, and it renamed the project to 'null'.
    def _clean(value: str) -> str:
        v = (value or "").strip()
        return "" if v.lower() in ("null", "none", "n/a", "unknown") else v

    title = _clean(parsed.title)
    if title:
        project.name = title
        project.codename = title.upper()
    project.genre = _clean(parsed.genre) or project.genre
    project.logline = _clean(parsed.logline) or project.logline
    # Only mark ingested if something real landed. Marking it on an
    # empty breakdown would permanently block a retry.
    project.screenplay_ingested = bool(parsed.scenes)
    repo.put(repo_mod.PROJECTS, project)

    events.emit(
        current_project_id(),
        EventType.SCREENPLAY_ANALYZED,
        f"Script broken down: {len(parsed.scenes)} scenes, {len(parsed.characters)} characters, "
        f"{len(location_to_id)} locations from '{title or project.name}'.",
        actor=AgentRole.CREATIVE,
        detail={"scenes": len(parsed.scenes), "characters": len(parsed.characters)},
    )
    return {
        "persisted": True,
        "scenes": len(parsed.scenes),
        "characters": len(parsed.characters),
        "locations": len(location_to_id),
        "title": title,
    }

"""Tools agents use to read and mutate real project state.

Every tool here is deliberately narrow and returns plain JSON-friendly
dicts, because these cross the LLM boundary. The point of this layer is
that agents cannot hallucinate application state: if the Continuity Agent
claims a contradiction, it had to call create_continuity_issue, and that
row is now in the database where the UI and the tests can both see it.

Tools emit events as a side effect, which is what makes the live Agent
Activity panel reflect genuine work rather than an animation.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
from typing import Any, Optional

import config
from api.deps import get_repo
from domain.enums import AgentRole, EventType, MemoryKind, Severity
from domain.models import (
    Budget,
    CastMember,
    Character,
    ContinuityIssue,
    Location,
    MemoryItem,
    ProductionConstraint,
    ProductionRisk,
    Project,
    Scene,
    Schedule,
)
from orchestration import events
from persistence import repository as repo_mod



# --- reads ----------------------------------------------------------------


def get_project() -> dict:
    """Returns the film's top-level facts: title, genre, logline, budget
    ceiling, target shoot days and start date.

    Use `title` when referring to the film. Do NOT use `source_file`: that
    is the name of the uploaded document, which is often unrelated to the
    film's actual title.
    """
    project = get_repo().get(repo_mod.PROJECTS, current_project_id(), Project)
    if project is None:
        return {"error": "project not found"}

    # A curated shape rather than a raw model dump. Dumping the model
    # exposed `name` and `screenplay_source_name` side by side with
    # nothing distinguishing them, and the Studio Director referred to the
    # film by its FILENAME in an executive summary - it said "a screenplay
    # for 'The Last Signal'" when the ingested title was "The Lighthouse
    # Signal". Naming the fields for their meaning removes the ambiguity.
    title_is_provisional = not project.is_demo and not project.screenplay_ingested

    data: dict[str, Any] = {
        "title": project.name,
        "genre": project.genre or None,
        "logline": project.logline or None,
        "synopsis": project.synopsis or None,
        "approved_budget": project.total_budget,
        "target_shoot_days": project.target_shoot_days,
        "principal_photography_start": (
            project.principal_photography_start.isoformat()
            if project.principal_photography_start
            else None
        ),
        "is_demo_film": project.is_demo,
    }

    if project.screenplay_source_name:
        data["source_file"] = project.screenplay_source_name
        data["source_file_note"] = (
            "This is the uploaded document's filename, NOT the film's title. "
            "Refer to the film as `title`."
        )

    if title_is_provisional:
        data["title_note"] = (
            "This title is a provisional placeholder derived from the filename; "
            "the screenplay has not been broken down yet, so genre and logline "
            "are unknown. Say so rather than inventing them."
        )

    return data


def get_production_status() -> dict:
    """Returns exactly what the production currently HAS, counted from the
    database. Call this before saying anything is missing.

    Exists because the Studio Director reported "we have no schedule,
    locations, or cast" in an executive summary while a three-day
    schedule and two locations were sitting in the database. It had no
    tool that could see either, and inferred their absence from the
    project's `target_shoot_days`, which is the APPROVED target and is
    zero for every uploaded screenplay. Counting the rows removes the
    inference.
    """
    repo = get_repo()
    project_id = current_project_id()

    schedules = repo.list(repo_mod.SCHEDULES, Schedule, project_id=project_id)
    schedule = next((s for s in schedules if not s.superseded), None)

    budgets = repo.list(repo_mod.BUDGETS, Budget, project_id=project_id)
    budget = next((b for b in budgets if not b.superseded), None)

    return {
        "scenes": repo.count(repo_mod.SCENES, project_id),
        "characters": repo.count(repo_mod.CHARACTERS, project_id),
        "locations": repo.count(repo_mod.LOCATIONS, project_id),
        "cast_members": repo.count(repo_mod.CAST, project_id),
        "crew_members": repo.count(repo_mod.CREW, project_id),
        "has_schedule": schedule is not None,
        "scheduled_days": len(schedule.days) if schedule else 0,
        "schedule_version": schedule.version if schedule else None,
        "has_budget": budget is not None,
        "projected_cost": budget.projected if budget else None,
        "approved_budget": budget.total_approved if budget else 0.0,
        "budget_version": budget.version if budget else None,
        "research_findings": repo.count(repo_mod.RESEARCH, project_id),
        "open_continuity_issues": repo.count(repo_mod.CONTINUITY, project_id),
        "risks": sum(
            1
            for r in repo.list(repo_mod.RISKS, ProductionRisk, project_id=project_id)
            if not r.superseded
        ),
        "note": (
            "These are row counts from the database, not estimates. If a number "
            "here is above zero, that thing EXISTS and you must not report it as "
            "missing. `approved_budget` of 0 means no budget was approved by a "
            "human, which is different from having produced no cost estimate."
        ),
    }


def get_screenplay_text(max_chars: int = 40000) -> dict:
    """Returns the uploaded screenplay's raw text, if the user supplied one.

    Call this FIRST when analysing the screenplay. If `has_screenplay` is
    false, no script was uploaded and you should work from the structured
    scene data via list_scenes instead.

    Args:
        max_chars: truncate beyond this many characters.
    """
    project = get_repo().get(repo_mod.PROJECTS, current_project_id(), Project)
    text = project.screenplay_text if project else ""
    if not text:
        return {"has_screenplay": False, "text": "", "truncated": False}
    return {
        "has_screenplay": True,
        "text": text[:max_chars],
        "truncated": len(text) > max_chars,
        "total_characters": len(text),
    }


def list_scenes(limit: int = 60) -> list[dict]:
    """Returns every scene with its heading, location, characters, props,
    complexity and dependencies. Use this before reasoning about the
    screenplay rather than guessing scene content."""
    scenes = get_repo().list(repo_mod.SCENES, Scene, project_id=current_project_id())
    scenes.sort(key=lambda s: s.number)
    return [s.model_dump(mode="json") for s in scenes[:limit]]


def get_scene(scene_number: int) -> dict:
    """Returns one scene in full by its number."""
    scenes = get_repo().list(repo_mod.SCENES, Scene, project_id=current_project_id())
    for scene in scenes:
        if scene.number == scene_number:
            return scene.model_dump(mode="json")
    return {"error": f"no scene numbered {scene_number}"}


def list_characters() -> list[dict]:
    """Returns the cast of characters and, importantly, the facts already
    established about each one. Check these before asserting anything new
    about a character."""
    rows = get_repo().list(repo_mod.CHARACTERS, Character, project_id=current_project_id())
    return [r.model_dump(mode="json") for r in rows]


def list_locations() -> list[dict]:
    """Returns filming locations with day rates, permit requirements and
    availability windows."""
    rows = get_repo().list(repo_mod.LOCATIONS, Location, project_id=current_project_id())
    return [r.model_dump(mode="json") for r in rows]


def list_cast() -> list[dict]:
    """Returns cast members, their rates, and the dates they are
    unavailable."""
    rows = get_repo().list(repo_mod.CAST, CastMember, project_id=current_project_id())
    return [r.model_dump(mode="json") for r in rows]


def list_constraints() -> list[dict]:
    """Returns active production constraints (actor availability, location
    holds, permits, weather)."""
    rows = get_repo().list(repo_mod.CONSTRAINTS, ProductionConstraint, project_id=current_project_id())
    return [r.model_dump(mode="json") for r in rows if r.active]


def get_budget() -> dict:
    """Returns the current budget with its line items, projection and
    remaining contingency."""
    budgets = get_repo().list(repo_mod.BUDGETS, Budget, project_id=current_project_id())
    current = next((b for b in budgets if not b.superseded), None)
    if current is None:
        return {"error": "no budget"}
    data = current.model_dump(mode="json")
    data["contingency"] = current.contingency
    data["utilization"] = current.utilization
    return data


def list_continuity_issues() -> list[dict]:
    """Returns continuity issues already recorded. Check this before
    creating one so the same contradiction is not reported twice."""
    rows = get_repo().list(repo_mod.CONTINUITY, ContinuityIssue, project_id=current_project_id())
    return [r.model_dump(mode="json") for r in rows]


def search_project_memory(query: str) -> list[dict]:
    """Searches shared project memory for previously established facts,
    constraints and decisions. Prefer this over assuming; it is how
    agents inherit what other agents already discovered."""
    rows = get_repo().search(repo_mod.MEMORY, MemoryItem, current_project_id(), query)
    return [r.model_dump(mode="json") for r in rows]


# --- writes ---------------------------------------------------------------


def save_memory(key: str, content: str, kind: str = "agent_output", tags: str = "") -> dict:
    """Stores a fact in shared project memory so other agents can find it.

    Args:
        key: short stable identifier, e.g. "marcus.no_vehicle".
        content: the fact itself, in one or two plain sentences.
        kind: one of screenplay_fact, character_fact, production_constraint,
            research_finding, decision, agent_output.
        tags: optional comma-separated tags to aid retrieval.
    """
    try:
        memory_kind = MemoryKind(kind)
    except ValueError:
        memory_kind = MemoryKind.AGENT_OUTPUT

    item = MemoryItem(
        project_id=current_project_id(),
        kind=memory_kind,
        key=key,
        content=content,
        tags=[t.strip() for t in tags.split(",") if t.strip()],
    )
    get_repo().put(repo_mod.MEMORY, item)
    events.emit(
        current_project_id(),
        EventType.MEMORY_UPDATED,
        f"Stored: {content[:110]}",
        tool_name="save_memory",
        detail={"key": key},
    )
    return {"saved": True, "key": key, "id": item.id}


def create_continuity_issue(
    title: str,
    established: str,
    conflict: str,
    recommendation: str = "",
    scene_number: Optional[int] = None,
    severity: str = "medium",
) -> dict:
    """Records a continuity contradiction you have actually verified.

    Args:
        title: one-line description of the contradiction.
        established: what the project already established, and where.
        conflict: what contradicts it.
        recommendation: how a human should resolve it.
        scene_number: the scene where the contradiction appears.
        severity: low, medium, high or critical.
    """
    issue = ContinuityIssue(
        project_id=current_project_id(),
        scene_number=scene_number,
        title=title,
        established=established,
        conflict=conflict,
        recommendation=recommendation,
        severity=_severity(severity),
    )
    get_repo().put(repo_mod.CONTINUITY, issue)
    events.emit(
        current_project_id(),
        EventType.CONTINUITY_ALERT_CREATED,
        f"Continuity issue: {title}",
        actor=AgentRole.CONTINUITY,
        tool_name="create_continuity_issue",
        detail={"scene_number": scene_number, "severity": severity},
    )
    return {"created": True, "id": issue.id}


def create_risk(title: str, description: str, severity: str = "medium", mitigation: str = "") -> dict:
    """Records a production risk with a concrete mitigation."""
    from orchestration import runner as runner_mod

    risk = ProductionRisk(
        project_id=current_project_id(),
        title=title,
        description=description,
        severity=_severity(severity),
        mitigation=mitigation,
        # Stamped so the run that raised it can supersede the previous
        # run's assessment when it finishes.
        run_id=runner_mod.current_run_id(),
    )
    get_repo().put(repo_mod.RISKS, risk)
    events.emit(
        current_project_id(),
        EventType.TASK_COMPLETED,
        f"Risk raised: {title}",
        tool_name="create_risk",
        detail={"severity": severity},
    )
    return {"created": True, "id": risk.id}


def update_scene_analysis(
    scene_number: int,
    complexity: Optional[int] = None,
    props: str = "",
    special_requirements: str = "",
    weather_sensitive: Optional[bool] = None,
) -> dict:
    """Writes analysis back onto a scene. This is how screenplay analysis
    becomes real state rather than prose.

    Args:
        scene_number: which scene to update.
        complexity: production complexity from 0 to 100.
        props: comma-separated props appearing in the scene.
        special_requirements: comma-separated special requirements, e.g.
            "Night shoot, Rain effect".
        weather_sensitive: whether weather could block the shoot.
    """
    repo = get_repo()
    scenes = repo.list(repo_mod.SCENES, Scene, project_id=current_project_id())
    scene = next((s for s in scenes if s.number == scene_number), None)
    if scene is None:
        return {"error": f"no scene numbered {scene_number}"}

    if complexity is not None:
        scene.complexity = max(0, min(100, complexity))
    if props.strip():
        scene.props = sorted({*scene.props, *[p.strip() for p in props.split(",") if p.strip()]})
    if special_requirements.strip():
        scene.special_requirements = sorted(
            {*scene.special_requirements, *[r.strip() for r in special_requirements.split(",") if r.strip()]}
        )
    if weather_sensitive is not None:
        scene.weather_sensitive = weather_sensitive

    repo.put(repo_mod.SCENES, scene)
    return {"updated": True, "scene_number": scene_number, "complexity": scene.complexity}


def _severity(value: str) -> Severity:
    try:
        return Severity(value.lower())
    except ValueError:
        return Severity.MEDIUM

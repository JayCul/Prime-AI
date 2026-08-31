"""Read endpoints over project state.

These are intentionally dumb: they return persisted state and nothing
else. Anything an agent "found" has to be in the database before it can
appear here, which is the mechanism that keeps the UI honest (brief S31).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.deps import get_repo
from domain.enums import DecisionStatus
from domain.models import (
    AgentInfo,
    AnalysisRun,
    Budget,
    CastMember,
    Character,
    ContinuityIssue,
    CrewMember,
    Decision,
    Location,
    ProductionConstraint,
    ProductionRisk,
    Project,
    ResearchFinding,
    Scene,
    Schedule,
)
from persistence import active_project, repository as repo_mod

router = APIRouter(prefix="/api/projects", tags=["projects"])


ACTIVE = "active"


def _resolve(project_id: str) -> str:
    """Maps the sentinel "active" onto whichever film is in focus.

    The frontend asks for /api/projects/active/... rather than naming a
    specific id, so switching projects needs no change to any request the
    UI makes, and a stale id can never outlive a switch.
    """
    return active_project.current_project_id() if project_id == ACTIVE else project_id


def _negated_iso(value: str) -> tuple:
    """Sort key that reverses an ISO timestamp without reversing the
    other keys it is combined with."""
    return tuple(-ord(c) for c in value)


def _needs(scene: Scene, *keywords: str) -> bool:
    """True when a scene's own stated requirements imply this kind of work."""
    haystack = " ".join(scene.special_requirements).lower()
    return any(keyword in haystack for keyword in keywords)


def _post_production_load(repo, project_id: str, scenes: list[Scene]) -> int:
    """How many real items are waiting in post.

    Shared with the sidebar counter so the badge can never disagree with
    the page it points at.
    """
    schedules = repo.list(repo_mod.SCHEDULES, Schedule, project_id=project_id)
    current = next((s for s in schedules if not s.superseded), None)

    scheduled: set[int] = set()
    if current:
        for day in current.days:
            scheduled.update(day.scene_numbers)

    # A scene only counts as missing coverage once a schedule exists to be
    # missing from. Before that every scene is trivially "unscheduled",
    # which badged the sidebar with 50 items on a project where the real
    # answer was simply that nothing had been planned yet.
    unscheduled = sum(1 for s in scenes if s.number not in scheduled) if current else 0
    post_work = sum(
        1
        for s in scenes
        if _needs(s, "vfx", "effect", "plate", "cgi", "adr", "sound", "audio", "rain", "crowd")
    )
    continuity = repo.list(repo_mod.CONTINUITY, ContinuityIssue, project_id=project_id)
    unresolved = sum(1 for c in continuity if c.status.value in ("open", "acknowledged"))
    return unscheduled + post_work + unresolved


@router.get("")
async def list_projects() -> dict:
    """Every film the studio holds, newest first, with the active one
    marked.

    Declared BEFORE the /{project_id} route: FastAPI matches in
    declaration order, so a literal path registered after a catch-all
    parameter would never be reached.
    """
    from api import visitor

    repo = get_repo()
    me = visitor.current()
    # Your own films, plus the shared demo. Someone else's uploaded
    # screenplay is not listed for you, which is what lets several people
    # use the hosted demo at the same time.
    projects = [
        p
        for p in repo.list(repo_mod.PROJECTS, Project)
        if p.owner_id == me or p.is_demo or p.owner_id == visitor.ANONYMOUS
    ]
    active = active_project.current_project_id()

    rows = []
    for project in projects:
        runs = repo.list(repo_mod.RUNS, AnalysisRun, project_id=project.id)
        finished = [r for r in runs if r.finished_at is not None]
        rows.append(
            {
                "id": project.id,
                "name": project.name,
                "codename": project.codename,
                "genre": project.genre,
                "is_demo": project.is_demo,
                "is_active": project.id == active,
                "screenplay_ingested": project.screenplay_ingested,
                "source_file": project.screenplay_source_name,
                "created_at": project.created_at.isoformat(),
                "scenes": repo.count(repo_mod.SCENES, project.id),
                "analyses": len(finished),
            }
        )

    # Your own films first and newest first within that, demo last: the
    # bundled demo is the thing you look at least once you have your own.
    rows.sort(key=lambda r: (r["is_demo"], _negated_iso(r["created_at"])))
    return {"active_project_id": active, "projects": rows}


@router.post("/{project_id}/activate")
async def activate_project(project_id: str) -> dict:
    """Switches which film the studio is working on."""
    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, project_id, Project)
    if project is None:
        raise HTTPException(404, f"unknown project {project_id}")

    from orchestration import runner

    # Switching mid-run would leave the running agents writing into one
    # project while the UI reads another.
    if runner.is_running():
        raise HTTPException(
            409, "An analysis is running. Wait for it to finish, or cancel it, before switching."
        )

    active_project.set_current_project_id(project_id)
    return {"activated": True, "project_id": project_id, "name": project.name}


@router.get("/{project_id}")
async def get_project(project_id: str) -> dict:
    project_id = _resolve(project_id)
    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, project_id, Project)
    if project is None:
        raise HTTPException(404, f"unknown project {project_id}")

    budgets = repo.list(repo_mod.BUDGETS, Budget, project_id=project_id)
    current_budget = next((b for b in budgets if not b.superseded), None)

    schedules = repo.list(repo_mod.SCHEDULES, Schedule, project_id=project_id)
    current_schedule = next((s for s in schedules if not s.superseded), None)

    scenes = repo.list(repo_mod.SCENES, Scene, project_id=project_id)
    continuity = repo.list(repo_mod.CONTINUITY, ContinuityIssue, project_id=project_id)
    # Only the current analysis's risks. Superseded rows stay on record
    # but must not be counted, or the badge keeps climbing every run.
    risks = [
        r
        for r in repo.list(repo_mod.RISKS, ProductionRisk, project_id=project_id)
        if not r.superseded
    ]
    decisions = repo.list(repo_mod.DECISIONS, Decision, project_id=project_id)

    open_issues = sum(1 for c in continuity if c.status.value == "open")
    # Only what actually needs the user. The Decisions page shows Approve
    # and Reject for AWAITING_APPROVAL alone, so counting anything else
    # would badge the sidebar with work nobody can action.
    pending_decisions = sum(1 for d in decisions if d.status == DecisionStatus.AWAITING_APPROVAL)

    # How much real content sits behind each sidebar entry. Served from
    # here because the shell already polls this endpoint, so the nav costs
    # no extra round trips. A zero means the section is genuinely empty
    # rather than unloaded, and the sidebar renders no badge at all.
    nav_counts = {
        "/script": len(scenes),
        "/schedule": len(current_schedule.days) if current_schedule else 0,
        "/budget": len(current_budget.items) if current_budget else 0,
        "/research": repo.count(repo_mod.RESEARCH, project_id),
        "/continuity": open_issues,
        "/risks": sum(1 for r in risks if not r.resolved),
        "/decisions": pending_decisions,
        "/post": _post_production_load(repo, project_id, scenes),
        "/agents": repo.count(repo_mod.AGENTS, project_id),
        "/history": repo.count(repo_mod.RUNS, project_id),
    }

    return {
        "project": project.model_dump(mode="json"),
        "counts": {
            "scenes": len(scenes),
            "locations": repo.count(repo_mod.LOCATIONS, project_id),
            "characters": repo.count(repo_mod.CHARACTERS, project_id),
            "open_continuity_issues": open_issues,
            "active_risks": sum(1 for r in risks if not r.resolved),
            "pending_decisions": pending_decisions,
        },
        "nav_counts": nav_counts,
        "budget": current_budget.model_dump(mode="json") if current_budget else None,
        "budget_derived": (
            {
                "contingency": current_budget.contingency,
                "utilization": current_budget.utilization,
            }
            if current_budget
            else None
        ),
        "schedule": current_schedule.model_dump(mode="json") if current_schedule else None,
    }


@router.get("/{project_id}/scenes")
async def list_scenes(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    scenes = get_repo().list(repo_mod.SCENES, Scene, project_id=project_id)
    return [s.model_dump(mode="json") for s in sorted(scenes, key=lambda s: s.number)]


@router.get("/{project_id}/characters")
async def list_characters(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.CHARACTERS, Character, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/locations")
async def list_locations(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.LOCATIONS, Location, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/cast")
async def list_cast(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.CAST, CastMember, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/crew")
async def list_crew(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.CREW, CrewMember, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/constraints")
async def list_constraints(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.CONSTRAINTS, ProductionConstraint, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/risks")
async def list_risks(project_id: str, include_superseded: bool = False) -> list[dict]:
    """Risks from the current analysis. Earlier assessments are retained
    and reachable with include_superseded, but are not the answer to
    "what are the risks"."""
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.RISKS, ProductionRisk, project_id=project_id)
    if not include_superseded:
        rows = [r for r in rows if not r.superseded]
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/continuity")
async def list_continuity(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.CONTINUITY, ContinuityIssue, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/research")
async def list_research(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.RESEARCH, ResearchFinding, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/decisions")
async def list_decisions(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.DECISIONS, Decision, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/agents")
async def list_agents(project_id: str) -> list[dict]:
    project_id = _resolve(project_id)
    rows = get_repo().list(repo_mod.AGENTS, AgentInfo, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/schedule")
async def get_schedule(project_id: str) -> dict:
    """The current shooting schedule with its days resolved to readable
    location and scene detail."""
    project_id = _resolve(project_id)
    repo = get_repo()
    schedules = repo.list(repo_mod.SCHEDULES, Schedule, project_id=project_id)
    current = next((s for s in schedules if not s.superseded), None)
    if current is None:
        return {"exists": False, "days": [], "versions": len(schedules)}

    locations = {l.id: l.name for l in repo.list(repo_mod.LOCATIONS, Location, project_id=project_id)}
    cast = {c.id: c.actor_name for c in repo.list(repo_mod.CAST, CastMember, project_id=project_id)}

    days = []
    for day in current.days:
        days.append(
            {
                **day.model_dump(mode="json"),
                "location_name": locations.get(day.location_id or "", "Unassigned"),
                "cast_names": [cast.get(cid, cid) for cid in day.cast_member_ids],
            }
        )

    return {
        "exists": True,
        "version": current.version,
        "versions": len(schedules),
        "rationale": current.rationale,
        "days": days,
        "total_estimated_cost": round(sum(d.estimated_cost for d in current.days), 2),
    }


@router.get("/{project_id}/post-production")
async def post_production(project_id: str) -> dict:
    """Post-production status, derived entirely from real project state.

    Deliberately does NOT invent capture data. Prime AI plans a shoot; it
    does not observe one, so there is no honest way to report "42 of 47
    scenes filmed". Reporting that anyway would be exactly the kind of
    fabricated dashboard the brief warns against.

    What it CAN say truthfully:
      - which scenes have no scheduled coverage (a real gap: after the
        crisis re-plan, dropped scenes show up here immediately)
      - which scenes imply VFX or audio post work, from their own
        special_requirements
      - which continuity issues are still unresolved and would follow the
        film into the edit
    """
    project_id = _resolve(project_id)
    repo = get_repo()
    scenes = repo.list(repo_mod.SCENES, Scene, project_id=project_id)
    if not scenes:
        return {"has_data": False}

    schedules = repo.list(repo_mod.SCHEDULES, Schedule, project_id=project_id)
    current = next((s for s in schedules if not s.superseded), None)

    scheduled: set[int] = set()
    if current:
        for day in current.days:
            scheduled.update(day.scene_numbers)

    locations = {l.id: l.name for l in repo.list(repo_mod.LOCATIONS, Location, project_id=project_id)}

    unscheduled = [
        {
            "number": s.number,
            "heading": s.heading,
            "location": locations.get(s.location_id or "", "Unassigned"),
            "complexity": s.complexity,
        }
        for s in sorted(scenes, key=lambda s: s.number)
        if s.number not in scheduled
    ]

    vfx = [
        {"number": s.number, "heading": s.heading, "requirements": s.special_requirements}
        for s in sorted(scenes, key=lambda s: s.number)
        if _needs(s, "vfx", "effect", "plate", "cgi")
    ]
    audio = [
        {"number": s.number, "heading": s.heading, "requirements": s.special_requirements}
        for s in sorted(scenes, key=lambda s: s.number)
        if _needs(s, "adr", "sound", "audio", "rain", "crowd")
    ]

    continuity = repo.list(repo_mod.CONTINUITY, ContinuityIssue, project_id=project_id)
    unresolved = [
        c.model_dump(mode="json") for c in continuity if c.status.value in ("open", "acknowledged")
    ]

    return {
        "has_data": True,
        "has_schedule": current is not None,
        "total_scenes": len(scenes),
        "scheduled_scenes": len(scheduled),
        "unscheduled_scenes": unscheduled,
        "vfx_scenes": vfx,
        "audio_scenes": audio,
        "unresolved_continuity": unresolved,
        # Stated explicitly so the UI cannot imply we know more than we do.
        "capture_tracking_available": False,
    }

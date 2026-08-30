"""Production crisis simulation: the demo centrepiece.

Injects a REAL disruption into project state - not a scripted animation.
The constraints created here are the same kind the agents already read,
and check_schedule_conflicts will genuinely detect the collisions, so the
recovery that follows is the agents actually solving a problem rather
than replaying a recording.

The disruption deliberately targets a day that the current schedule
already uses, so it invalidates real work rather than being a hypothetical.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException

from api.deps import get_repo
from domain.enums import AgentRole, ConstraintKind, EventType, Severity
from domain.models import CastMember, Location, ProductionConstraint, Schedule
from orchestration import events
from persistence import repository as repo_mod

router = APIRouter(prefix="/api/crisis", tags=["crisis"])

_CRISIS_KINDS = ("crisis_actor", "crisis_location", "crisis_weather")


def _crisis_id(kind: str, project_id: str) -> str:
    """Crisis constraint ids must carry their project.

    The documents table is keyed by (collection, id), so fixed ids like
    "crisis_actor" collide across films: simulating a crisis on a second
    project overwrote the first project's row, and clearing one deleted
    the other's. Demonstrated directly against the repository - after
    two projects wrote id "crisis_actor", the first had zero constraints
    and the second had one. Same defect the agent roster had.
    """
    return f"{project_id}_{kind}"


def _crisis_ids(project_id: str) -> tuple[str, ...]:
    return tuple(_crisis_id(kind, project_id) for kind in _CRISIS_KINDS)


def _current_schedule(repo) -> Schedule | None:
    schedules = repo.list(repo_mod.SCHEDULES, Schedule, project_id=current_project_id())
    return next((s for s in schedules if not s.superseded), None)


@router.get("/status")
async def crisis_status() -> dict:
    repo = get_repo()
    constraints = repo.list(repo_mod.CONSTRAINTS, ProductionConstraint, project_id=current_project_id())
    ids = _crisis_ids(current_project_id())
    active = [c for c in constraints if c.id in ids and c.active]
    schedule = _current_schedule(repo)
    return {
        "crisis_active": bool(active),
        "disruptions": [c.description for c in active],
        "has_schedule": schedule is not None,
    }


@router.post("/simulate")
async def simulate_crisis() -> dict:
    """Injects the disruption. Requires an existing schedule: a crisis
    that invalidates nothing is not a crisis, and the recovery would have
    nothing real to re-plan."""
    repo = get_repo()
    schedule = _current_schedule(repo)
    if schedule is None or not schedule.days:
        raise HTTPException(
            409,
            "No shooting schedule exists yet. Run an analysis first so the crisis has a real "
            "plan to disrupt.",
        )

    # Target a day the schedule genuinely uses, mid-shoot so there is work
    # either side of it.
    target = schedule.days[min(len(schedule.days) - 1, max(0, len(schedule.days) // 2))]
    target_date = target.shoot_date or (date.today() + timedelta(days=target.day_number))

    cast = repo.list(repo_mod.CAST, CastMember, project_id=current_project_id())
    locations = {l.id: l for l in repo.list(repo_mod.LOCATIONS, Location, project_id=current_project_id())}

    # 1. The lead actor scheduled that day becomes unavailable.
    lead = None
    if target.cast_member_ids:
        lead = next((c for c in cast if c.id == target.cast_member_ids[0]), None)
    if lead is None and cast:
        lead = cast[0]

    disruptions: list[str] = []

    if lead is not None:
        if target_date not in lead.unavailable_dates:
            lead.unavailable_dates = [*lead.unavailable_dates, target_date]
            repo.put(repo_mod.CAST, lead)
        repo.put(
            repo_mod.CONSTRAINTS,
            ProductionConstraint(
                id=_crisis_id("crisis_actor", current_project_id()),
                project_id=current_project_id(),
                kind=ConstraintKind.ACTOR_AVAILABILITY,
                description=f"{lead.actor_name} is no longer available on {target_date.isoformat()} "
                f"(shooting day {target.day_number}).",
                severity=Severity.CRITICAL,
                detail={
                    "cast_member_id": lead.id,
                    "blocked_dates": [target_date.isoformat()],
                    "day_number": target.day_number,
                },
                discovered_by=AgentRole.PRODUCTION,
            ),
        )
        disruptions.append(f"{lead.actor_name} unavailable on day {target.day_number}")

    # 2. That day's location is released early.
    location = locations.get(target.location_id) if target.location_id else None
    if location is not None:
        location.available_until = target_date - timedelta(days=1)
        repo.put(repo_mod.LOCATIONS, location)
        repo.put(
            repo_mod.CONSTRAINTS,
            ProductionConstraint(
                id=_crisis_id("crisis_location", current_project_id()),
                project_id=current_project_id(),
                kind=ConstraintKind.LOCATION_AVAILABILITY,
                description=f"{location.name} is released to another production from "
                f"{target_date.isoformat()}; it is only held through "
                f"{location.available_until.isoformat()}.",
                severity=Severity.CRITICAL,
                detail={
                    "location_id": location.id,
                    "available_until": location.available_until.isoformat(),
                    "day_number": target.day_number,
                },
                discovered_by=AgentRole.PRODUCTION,
            ),
        )
        disruptions.append(f"{location.name} unavailable from day {target.day_number}")

    # 3. Weather risk on a weather-sensitive scene that day.
    repo.put(
        repo_mod.CONSTRAINTS,
        ProductionConstraint(
            id=_crisis_id("crisis_weather", current_project_id()),
            project_id=current_project_id(),
            kind=ConstraintKind.WEATHER,
            description=f"Severe weather forecast for {target_date.isoformat()}, affecting exterior "
            f"work scheduled that day.",
            severity=Severity.HIGH,
            detail={"date": target_date.isoformat(), "day_number": target.day_number},
            discovered_by=AgentRole.PRODUCTION,
        ),
    )
    disruptions.append(f"Severe weather forecast for day {target.day_number}")

    events.emit(
        current_project_id(),
        EventType.PRODUCTION_DISRUPTION,
        "Production disruption detected: " + "; ".join(disruptions) + ".",
        actor=AgentRole.STUDIO_DIRECTOR,
        detail={"day_number": target.day_number, "date": target_date.isoformat()},
    )

    return {
        "simulated": True,
        "day_number": target.day_number,
        "date": target_date.isoformat(),
        "disruptions": disruptions,
        "affected_scenes": target.scene_numbers,
    }


@router.post("/clear")
async def clear_crisis() -> dict:
    """Removes the injected disruption, for re-running the demo."""
    repo = get_repo()
    # Scoped, or clearing one film's crisis deletes another film's.
    for cid in _crisis_ids(current_project_id()):
        repo.delete(repo_mod.CONSTRAINTS, cid)
    return {"cleared": True}


@router.post("/reset-demo")
async def reset_demo() -> dict:
    """Full demo reset: restores Project Aurora exactly as seeded and
    clears everything a previous run produced.

    Required by the brief (S27): the demo must be resettable and
    deterministic. Without this, a second demo starts from whatever the
    first one left behind, which is the fastest way to make a live
    demonstration behave differently from the rehearsal.
    """
    import config
    from persistence import active_project
    from persistence.seed_aurora import seed

    repo = get_repo()

    # Reset the DEMO, not whatever happens to be in focus. This cleared
    # current_project_id(), which after an upload is the user's own film,
    # so resetting the demo would have deleted their screenplay, scenes
    # and analyses instead of Aurora's.
    repo.clear_project(config.PROJECT_ID)
    seed(repo, force=True)
    active_project.clear()

    events.emit(
        config.PROJECT_ID,
        EventType.PROJECT_CREATED,
        "Demo reset: Project Aurora restored to its initial state.",
        actor=AgentRole.STUDIO_DIRECTOR,
    )
    return {"reset": True, "project": "Project Aurora", "uploaded_projects_kept": True}

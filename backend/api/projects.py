"""Read endpoints over project state.

These are intentionally dumb: they return persisted state and nothing
else. Anything an agent "found" has to be in the database before it can
appear here, which is the mechanism that keeps the UI honest (brief S31).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api.deps import get_repo
from domain.models import (
    AgentInfo,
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
from persistence import repository as repo_mod

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("/{project_id}")
async def get_project(project_id: str) -> dict:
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
    risks = repo.list(repo_mod.RISKS, ProductionRisk, project_id=project_id)

    return {
        "project": project.model_dump(mode="json"),
        "counts": {
            "scenes": len(scenes),
            "locations": repo.count(repo_mod.LOCATIONS, project_id),
            "characters": repo.count(repo_mod.CHARACTERS, project_id),
            "open_continuity_issues": sum(1 for c in continuity if c.status.value == "open"),
            "active_risks": sum(1 for r in risks if not r.resolved),
        },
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
    scenes = get_repo().list(repo_mod.SCENES, Scene, project_id=project_id)
    return [s.model_dump(mode="json") for s in sorted(scenes, key=lambda s: s.number)]


@router.get("/{project_id}/characters")
async def list_characters(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.CHARACTERS, Character, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/locations")
async def list_locations(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.LOCATIONS, Location, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/cast")
async def list_cast(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.CAST, CastMember, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/crew")
async def list_crew(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.CREW, CrewMember, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/constraints")
async def list_constraints(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.CONSTRAINTS, ProductionConstraint, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/risks")
async def list_risks(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.RISKS, ProductionRisk, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/continuity")
async def list_continuity(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.CONTINUITY, ContinuityIssue, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/research")
async def list_research(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.RESEARCH, ResearchFinding, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/decisions")
async def list_decisions(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.DECISIONS, Decision, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/agents")
async def list_agents(project_id: str) -> list[dict]:
    rows = get_repo().list(repo_mod.AGENTS, AgentInfo, project_id=project_id)
    return [r.model_dump(mode="json") for r in rows]


@router.get("/{project_id}/schedule")
async def get_schedule(project_id: str) -> dict:
    """The current shooting schedule with its days resolved to readable
    location and scene detail."""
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

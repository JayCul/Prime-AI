"""Scheduling and budget tools.

The Scheduling and Finance agents decide WHAT the schedule and budget
should be; these tools do the arithmetic and the persistence. That split
matters: an LLM asked to total 24 line items will occasionally get it
wrong, and a budget that does not add up is worse than no budget. So the
agent supplies structure and judgement, and Python supplies the sums.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
from datetime import date, timedelta
from typing import Optional

from api.deps import get_repo
from domain.enums import AgentRole, BudgetCategory, EventType
from domain.models import (
    Budget,
    BudgetItem,
    CastMember,
    Location,
    Project,
    Scene,
    Schedule,
    ScheduleDay,
)
from orchestration import events
from persistence import repository as repo_mod


def get_schedule() -> dict:
    """Returns the current shooting schedule, or an empty one if none has
    been built yet."""
    schedules = get_repo().list(repo_mod.SCHEDULES, Schedule, project_id=current_project_id())
    current = next((s for s in schedules if not s.superseded), None)
    if current is None:
        return {"exists": False, "days": []}
    data = current.model_dump(mode="json")
    data["exists"] = True
    return data


def build_schedule(day_plan: str, rationale: str = "") -> dict:
    """Creates a new shooting schedule from a day-by-day plan.

    Scenes are grouped into days by location to minimise company moves,
    which is the single biggest lever on cost.

    Args:
        day_plan: the schedule, one day per line, as
            "day_number | location_id | scene_numbers"
            with scene numbers comma-separated, e.g.
            "1 | loc_warehouse | 14,37"
            "2 | loc_waterfront | 32"
        rationale: why this ordering, in two or three sentences.
    """
    repo = get_repo()
    scenes = {s.number: s for s in repo.list(repo_mod.SCENES, Scene, project_id=current_project_id())}
    locations = {l.id: l for l in repo.list(repo_mod.LOCATIONS, Location, project_id=current_project_id())}
    cast = repo.list(repo_mod.CAST, CastMember, project_id=current_project_id())
    project = repo.get(repo_mod.PROJECTS, current_project_id(), Project)

    start = (project.principal_photography_start if project else None) or date.today()

    days: list[ScheduleDay] = []
    errors: list[str] = []

    for raw in day_plan.strip().splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3:
            errors.append(f"skipped malformed line: {line[:60]}")
            continue
        try:
            day_number = int(parts[0])
        except ValueError:
            errors.append(f"skipped line with non-numeric day: {line[:60]}")
            continue

        location_id = parts[1] or None
        if location_id and location_id not in locations:
            errors.append(f"day {day_number}: unknown location '{location_id}'")
            location_id = None

        scene_numbers: list[int] = []
        for token in parts[2].split(","):
            token = token.strip()
            if not token:
                continue
            try:
                n = int(token)
            except ValueError:
                errors.append(f"day {day_number}: non-numeric scene '{token}'")
                continue
            if n not in scenes:
                errors.append(f"day {day_number}: scene {n} does not exist")
                continue
            scene_numbers.append(n)

        # Cost is computed here, never taken from the model.
        location = locations.get(location_id) if location_id else None
        day_cost = float(location.day_rate) if location else 0.0
        cast_ids: list[str] = []
        for n in scene_numbers:
            for char_id in scenes[n].character_ids:
                member = next((c for c in cast if c.character_id == char_id), None)
                if member and member.id not in cast_ids:
                    cast_ids.append(member.id)
        day_cost += sum(
            float(next(c.daily_rate for c in cast if c.id == cid)) for cid in cast_ids
        )

        days.append(
            ScheduleDay(
                project_id=current_project_id(),
                day_number=day_number,
                shoot_date=start + timedelta(days=day_number - 1),
                location_id=location_id,
                scene_numbers=scene_numbers,
                cast_member_ids=cast_ids,
                estimated_cost=round(day_cost, 2),
            )
        )

    if not days:
        return {"created": False, "error": "no valid days parsed", "details": errors}

    days.sort(key=lambda d: d.day_number)

    existing = repo.list(repo_mod.SCHEDULES, Schedule, project_id=current_project_id())
    for old in existing:
        if not old.superseded:
            old.superseded = True
            repo.put(repo_mod.SCHEDULES, old)

    schedule = Schedule(
        project_id=current_project_id(),
        version=len(existing) + 1,
        days=days,
        rationale=rationale,
    )
    repo.put(repo_mod.SCHEDULES, schedule)

    events.emit(
        current_project_id(),
        EventType.SCHEDULE_GENERATED,
        f"Schedule v{schedule.version}: {len(days)} shooting days, "
        f"{sum(len(d.scene_numbers) for d in days)} scenes.",
        actor=AgentRole.SCHEDULING,
        tool_name="build_schedule",
        detail={"version": schedule.version, "days": len(days)},
    )
    return {
        "created": True,
        "version": schedule.version,
        "days": len(days),
        "scenes_scheduled": sum(len(d.scene_numbers) for d in days),
        "estimated_total": round(sum(d.estimated_cost for d in days), 2),
        "warnings": errors,
    }


def check_schedule_conflicts() -> dict:
    """Checks the current schedule against known constraints: actor
    unavailability and location availability windows. Call this after
    building a schedule; a schedule that violates a hard constraint is
    not a schedule."""
    repo = get_repo()
    schedule_data = get_schedule()
    if not schedule_data.get("exists"):
        return {"checked": False, "error": "no schedule to check"}

    cast = {c.id: c for c in repo.list(repo_mod.CAST, CastMember, project_id=current_project_id())}
    locations = {l.id: l for l in repo.list(repo_mod.LOCATIONS, Location, project_id=current_project_id())}

    conflicts: list[dict] = []
    for day in schedule_data["days"]:
        shoot_date = day.get("shoot_date")
        if not shoot_date:
            continue
        d = date.fromisoformat(shoot_date)

        for cid in day.get("cast_member_ids", []):
            member = cast.get(cid)
            if member and d in [x for x in member.unavailable_dates]:
                conflicts.append(
                    {
                        "day": day["day_number"],
                        "date": shoot_date,
                        "kind": "actor_unavailable",
                        "detail": f"{member.actor_name} is unavailable on {shoot_date}",
                    }
                )

        loc = locations.get(day.get("location_id"))
        if loc:
            if loc.available_until and d > loc.available_until:
                conflicts.append(
                    {
                        "day": day["day_number"],
                        "date": shoot_date,
                        "kind": "location_unavailable",
                        "detail": f"{loc.name} is only held through {loc.available_until.isoformat()}",
                    }
                )
            if loc.available_from and d < loc.available_from:
                conflicts.append(
                    {
                        "day": day["day_number"],
                        "date": shoot_date,
                        "kind": "location_unavailable",
                        "detail": f"{loc.name} is not available until {loc.available_from.isoformat()}",
                    }
                )

    return {"checked": True, "conflict_count": len(conflicts), "conflicts": conflicts}


def build_budget(line_items: str, total_approved: Optional[float] = None, notes: str = "") -> dict:
    """Creates a new budget version from line items. Totals are computed
    here, not taken from you.

    Args:
        line_items: one per line, as "category | description | amount",
            e.g. "cast | Principal cast, 24 days | 168400".
            Valid categories: cast, crew, locations, equipment, vfx,
            transport, permits, contingency, other.
        total_approved: the approved ceiling. Defaults to the project's.
        notes: assumptions behind the estimate.
    """
    repo = get_repo()
    project = repo.get(repo_mod.PROJECTS, current_project_id(), Project)
    existing = repo.list(repo_mod.BUDGETS, Budget, project_id=current_project_id())

    ceiling = total_approved
    if ceiling is None:
        current = next((b for b in existing if not b.superseded), None)
        ceiling = current.total_approved if current else (project.total_budget if project else 0.0)

    budget = Budget(
        project_id=current_project_id(),
        version=len(existing) + 1,
        total_approved=float(ceiling or 0.0),
        notes=notes,
        is_estimate=True,
    )

    items: list[BudgetItem] = []
    warnings: list[str] = []
    for raw in line_items.strip().splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) < 3:
            warnings.append(f"skipped malformed line: {line[:60]}")
            continue
        try:
            amount = float(parts[2].replace(",", "").replace("$", ""))
        except ValueError:
            warnings.append(f"skipped non-numeric amount: {line[:60]}")
            continue
        try:
            category = BudgetCategory(parts[0].lower())
        except ValueError:
            category = BudgetCategory.OTHER
        items.append(
            BudgetItem(budget_id=budget.id, category=category, description=parts[1], amount=amount)
        )

    if not items:
        return {"created": False, "error": "no valid line items parsed", "details": warnings}

    budget.items = items
    budget.projected = round(sum(i.amount for i in items), 2)  # computed, not asserted

    for old in existing:
        if not old.superseded:
            old.superseded = True
            repo.put(repo_mod.BUDGETS, old)
    repo.put(repo_mod.BUDGETS, budget)

    events.emit(
        current_project_id(),
        EventType.BUDGET_UPDATED,
        f"Budget v{budget.version}: ${budget.projected:,.0f} projected against "
        f"${budget.total_approved:,.0f} approved.",
        actor=AgentRole.FINANCE,
        tool_name="build_budget",
        detail={"version": budget.version, "projected": budget.projected},
    )
    return {
        "created": True,
        "version": budget.version,
        "projected": budget.projected,
        "total_approved": budget.total_approved,
        "contingency": round(budget.contingency, 2),
        "utilization_percent": round(budget.utilization * 100, 1),
        "over_budget": budget.projected > budget.total_approved,
        "warnings": warnings,
    }

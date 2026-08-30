"""The Director must be able to observe what it is asked to verify.

Its instruction says to check the specialists' conclusions against real
state, but its toolset contained no way to see the schedule, the
locations or the scenes. It duly reported "we have no schedule,
locations, or cast" in an executive summary while a three-day schedule
and two locations sat in the database, inferring their absence from
`target_shoot_days`, which is the APPROVED target and is zero for every
uploaded screenplay.

An assessment that understates the work is as damaging as one that
overstates it, and it is the first thing anyone reads.
"""

from __future__ import annotations

from agents.director import build_director_synthesizer
from domain.models import Location, Schedule, ScheduleDay
from persistence import repository as repo_mod
from persistence.active_project import current_project_id
from tools.project_tools import get_production_status


def _tool_names(agent):
    return {t.name for t in agent.tools}


def test_the_synthesiser_can_see_the_schedule_and_the_scenes():
    tools = _tool_names(build_director_synthesizer())
    assert "get_production_status" in tools, (
        "the Director cannot verify what exists without this"
    )
    assert "get_schedule" in tools


def test_production_status_reports_a_schedule_that_exists(repo):
    """The exact false claim, pinned: a schedule in the database must be
    reported as present."""
    project_id = current_project_id()
    repo.put(
        repo_mod.SCHEDULES,
        Schedule(
            project_id=project_id,
            version=1,
            days=[
                ScheduleDay(project_id=project_id, day_number=1, scene_numbers=[1, 2]),
                ScheduleDay(project_id=project_id, day_number=2, scene_numbers=[3]),
                ScheduleDay(project_id=project_id, day_number=3, scene_numbers=[4, 5]),
            ],
        ),
    )

    status = get_production_status()
    assert status["has_schedule"] is True
    assert status["scheduled_days"] == 3


def test_production_status_counts_locations(repo):
    project_id = current_project_id()
    before = get_production_status()["locations"]
    repo.put(repo_mod.LOCATIONS, Location(project_id=project_id, name="Lighthouse"))
    assert get_production_status()["locations"] == before + 1


def test_production_status_separates_an_estimate_from_an_approval(repo):
    """A zero approved budget is a human decision still owed, not an
    absent estimate. Conflating them is what produced "we have no
    budget" alongside a costed projection."""
    from tools.schedule_tools import build_budget

    build_budget(line_items="cast | principals | 39600", total_approved=0)

    status = get_production_status()
    assert status["has_budget"] is True
    assert status["projected_cost"] == 39600
    assert status["approved_budget"] == 0.0
    assert "different from having produced no cost estimate" in status["note"]

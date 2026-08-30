"""Sidebar badges must agree with the page they point at.

A counter that disagrees with its own page is worse than no counter: it
sends the user looking for work that is not there, or hides work that is.
These compare each badge against the endpoint that actually renders the
section, so the two cannot drift apart silently.
"""

from __future__ import annotations

import pytest

from api import projects
from persistence.seed_aurora import PROJECT_ID


@pytest.mark.asyncio
async def test_script_badge_matches_the_scenes_endpoint():
    overview = await projects.get_project(PROJECT_ID)
    scenes = await projects.list_scenes(PROJECT_ID)
    assert overview["nav_counts"]["/script"] == len(scenes)


@pytest.mark.asyncio
async def test_risks_badge_counts_only_unresolved_risks():
    overview = await projects.get_project(PROJECT_ID)
    risks = await projects.list_risks(PROJECT_ID)
    assert overview["nav_counts"]["/risks"] == sum(1 for r in risks if not r["resolved"])


@pytest.mark.asyncio
async def test_research_badge_matches_the_research_endpoint():
    overview = await projects.get_project(PROJECT_ID)
    findings = await projects.list_research(PROJECT_ID)
    assert overview["nav_counts"]["/research"] == len(findings)


@pytest.mark.asyncio
async def test_schedule_badge_counts_shooting_days():
    overview = await projects.get_project(PROJECT_ID)
    schedule = await projects.get_schedule(PROJECT_ID)
    assert overview["nav_counts"]["/schedule"] == len(schedule["days"])


@pytest.mark.asyncio
async def test_decisions_badge_counts_only_what_a_human_can_action():
    """The Decisions page shows Approve and Reject for awaiting_approval
    alone, so badging anything else would advertise work nobody can do."""
    overview = await projects.get_project(PROJECT_ID)
    decisions = await projects.list_decisions(PROJECT_ID)
    expected = sum(1 for d in decisions if d["status"] == "awaiting_approval")
    assert overview["nav_counts"]["/decisions"] == expected


@pytest.mark.asyncio
async def test_continuity_badge_counts_only_open_issues():
    overview = await projects.get_project(PROJECT_ID)
    issues = await projects.list_continuity(PROJECT_ID)
    assert overview["nav_counts"]["/continuity"] == sum(
        1 for i in issues if i["status"] == "open"
    )


@pytest.mark.asyncio
async def test_every_badge_is_a_non_negative_integer():
    """A None or a float would render as garbage in the sidebar."""
    overview = await projects.get_project(PROJECT_ID)
    for path, count in overview["nav_counts"].items():
        assert isinstance(count, int), f"{path} count is not an int: {count!r}"
        assert count >= 0, f"{path} count is negative"

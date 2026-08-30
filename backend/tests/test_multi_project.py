"""A second screenplay must not destroy the first.

Prime AI was single-project: one row with a fixed id, overwritten on every
upload, with the previous film's scenes, characters, locations, budget and
schedule deleted to make room. Analysing a second screenplay therefore
threw the first one away, and the analysis history pointed at films that
no longer existed.

These pin the behaviour that makes the project switcher meaningful.
"""

from __future__ import annotations

import config
import pytest

from api import projects as projects_api
from api.script_upload import _apply_screenplay
from domain.models import Project, Scene
from persistence import active_project, repository as repo_mod
from persistence.agent_roster import agent_id
from domain.enums import AgentRole

SCRIPT_A = "INT. LIGHTHOUSE - NIGHT\n" * 40
SCRIPT_B = "EXT. DESERT - DAY\n" * 40


def test_uploading_a_screenplay_creates_a_new_project(repo):
    before = len(repo.list(repo_mod.PROJECTS, Project))
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    after = repo.list(repo_mod.PROJECTS, Project)

    assert len(after) == before + 1
    assert any(p.name == "First Film" for p in after)


def test_a_second_upload_does_not_delete_the_first_film(repo):
    """The regression this whole change exists for."""
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    first_id = active_project.current_project_id()
    repo.put(repo_mod.SCENES, Scene(project_id=first_id, number=1, heading="INT. LIGHTHOUSE"))

    _apply_screenplay(SCRIPT_B, "second-film.txt")
    second_id = active_project.current_project_id()

    assert second_id != first_id, "the second upload reused the first project"

    first = repo.get(repo_mod.PROJECTS, first_id, Project)
    assert first is not None, "the first film was deleted"
    assert first.screenplay_text == SCRIPT_A, "the first film's screenplay was overwritten"
    assert len(repo.list(repo_mod.SCENES, Scene, project_id=first_id)) == 1


def test_the_demo_survives_an_upload(repo):
    _apply_screenplay(SCRIPT_A, "first-film.txt")

    demo = repo.get(repo_mod.PROJECTS, config.PROJECT_ID, Project)
    assert demo is not None
    assert demo.is_demo
    assert len(repo.list(repo_mod.SCENES, Scene, project_id=config.PROJECT_ID)) > 0


def test_a_new_project_starts_with_no_inherited_production_data(repo):
    """Isolation now comes from scope rather than from clearing: a fresh
    project simply never had the demo's cast, budget or locations."""
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    new_id = active_project.current_project_id()

    for collection in (repo_mod.SCENES, repo_mod.CAST, repo_mod.LOCATIONS, repo_mod.BUDGETS):
        assert repo.count(collection, new_id) == 0, f"{collection} leaked into the new project"

    project = repo.get(repo_mod.PROJECTS, new_id, Project)
    assert project.total_budget == 0.0
    assert project.target_shoot_days == 0


def test_each_project_gets_its_own_agent_roster(repo):
    """Agent ids were "agent_<role>" with no project in them, so a second
    project's Studio Director would have overwritten the first's row and
    taken its task counts with it."""
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    first_id = active_project.current_project_id()
    _apply_screenplay(SCRIPT_B, "second-film.txt")
    second_id = active_project.current_project_id()

    assert agent_id(first_id, AgentRole.STUDIO_DIRECTOR) != agent_id(
        second_id, AgentRole.STUDIO_DIRECTOR
    )
    assert repo.count(repo_mod.AGENTS, first_id) == 7
    assert repo.count(repo_mod.AGENTS, second_id) == 7


def test_uploading_puts_the_new_film_in_focus(repo):
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    project = repo.get(repo_mod.PROJECTS, active_project.current_project_id(), Project)
    assert project.screenplay_source_name == "first-film.txt"


@pytest.mark.asyncio
async def test_the_active_sentinel_follows_the_switch(repo):
    """The frontend asks for /api/projects/active/..., so the sentinel has
    to resolve to whatever was most recently activated."""
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    first_id = active_project.current_project_id()
    _apply_screenplay(SCRIPT_B, "second-film.txt")

    resolved = await projects_api.get_project("active")
    assert resolved["project"]["screenplay_source_name"] == "second-film.txt"

    await projects_api.activate_project(first_id)
    resolved = await projects_api.get_project("active")
    assert resolved["project"]["screenplay_source_name"] == "first-film.txt"


@pytest.mark.asyncio
async def test_listing_marks_exactly_one_project_active(repo):
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    _apply_screenplay(SCRIPT_B, "second-film.txt")

    listing = await projects_api.list_projects()
    active = [p for p in listing["projects"] if p["is_active"]]
    assert len(active) == 1
    assert active[0]["id"] == listing["active_project_id"]
    # The demo sorts last once the user has films of their own.
    assert listing["projects"][-1]["is_demo"] is True


def test_a_deleted_active_project_falls_back_to_the_demo(repo):
    """A dangling selection must never leave the app pointing at nothing."""
    _apply_screenplay(SCRIPT_A, "first-film.txt")
    orphan = active_project.current_project_id()
    repo.clear_project(orphan)

    assert active_project.current_project_id() == config.PROJECT_ID

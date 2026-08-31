"""Two people using the hosted demo must not collide.

The whole of the sharing problem lived in one global row: "which project
is active" was a single value for the entire deployment, so one visitor
uploading a screenplay silently changed what everyone else was looking
at. Projects themselves were already separate.

Anonymous ids, not accounts. The id names a workspace, not a person.
"""

from __future__ import annotations

import pytest

from api import projects as projects_api, visitor
from api.script_upload import _apply_screenplay
from domain.models import Project
from persistence import active_project, repository as repo_mod
import config

SCRIPT_A = "INT. LIGHTHOUSE - NIGHT\n" * 40
SCRIPT_B = "EXT. DESERT - DAY\n" * 40


@pytest.fixture(autouse=True)
def reset_visitor():
    visitor.set_current(visitor.ANONYMOUS)
    yield
    visitor.set_current(visitor.ANONYMOUS)


def test_each_visitor_has_their_own_active_project(repo):
    """The exact bug: one person's upload used to change what everyone
    else was looking at."""
    visitor.set_current("alice")
    _apply_screenplay(SCRIPT_A, "alice-film.txt")
    alice_project = active_project.current_project_id()

    visitor.set_current("bob")
    assert active_project.current_project_id() == config.PROJECT_ID, (
        "Bob was moved onto Alice's film by her upload"
    )

    _apply_screenplay(SCRIPT_B, "bob-film.txt")
    bob_project = active_project.current_project_id()
    assert bob_project != alice_project

    visitor.set_current("alice")
    assert active_project.current_project_id() == alice_project, (
        "Bob's upload changed what Alice was looking at"
    )


def test_an_upload_is_owned_by_whoever_made_it(repo):
    visitor.set_current("alice")
    _apply_screenplay(SCRIPT_A, "alice-film.txt")
    project = repo.get(repo_mod.PROJECTS, active_project.current_project_id(), Project)
    assert project.owner_id == "alice"


@pytest.mark.asyncio
async def test_the_project_list_shows_your_films_and_the_demo_only(repo):
    visitor.set_current("alice")
    _apply_screenplay(SCRIPT_A, "alice-film.txt")
    visitor.set_current("bob")
    _apply_screenplay(SCRIPT_B, "bob-film.txt")

    visitor.set_current("alice")
    names = [p["name"] for p in (await projects_api.list_projects())["projects"]]
    assert "Alice Film" in names
    assert "Bob Film" not in names, "Alice can see Bob's uploaded screenplay"
    assert any(p["is_demo"] for p in (await projects_api.list_projects())["projects"]), (
        "the shared demo should still be offered to everyone"
    )


def test_a_visitor_id_cannot_smuggle_anything_into_a_key(repo):
    """Ids arrive from the network and end up in database keys."""
    visitor.set_current("../../etc/passwd")
    assert "/" not in visitor.current()
    visitor.set_current("a" * 500)
    assert len(visitor.current()) <= 64
    visitor.set_current("")
    assert visitor.current() == visitor.ANONYMOUS


@pytest.mark.asyncio
async def test_a_background_task_keeps_the_visitor_that_started_it(repo):
    """An analysis runs in a task created after the response is sent.
    asyncio.create_task copies the context, and the whole design depends
    on that: if it did not hold, agents would write into the wrong
    workspace halfway through a run."""
    import asyncio

    visitor.set_current("alice")
    seen = {}

    async def background():
        await asyncio.sleep(0.01)
        seen["visitor"] = visitor.current()

    task = asyncio.create_task(background())
    # The request finishes and another visitor arrives meanwhile.
    visitor.set_current("bob")
    await task

    assert seen["visitor"] == "alice", (
        "the background analysis inherited the wrong workspace"
    )

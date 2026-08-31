"""Nothing may carry a fixed id across projects.

The document store is keyed by (collection, id), so any row written with
a constant id belongs to whichever project wrote it last. This has now
bitten three times: agent rosters, crisis constraints, and it is the
reason risks needed run scoping. These tests exist so the next one is
caught here rather than in a demo.

Also covers the Remove button on New Analysis, which was dead for two
independent reasons at once.
"""

from __future__ import annotations

import pytest

from api import script_upload
from api.script_upload import _apply_screenplay, clear_script
from domain.enums import AgentRole, ConstraintKind, Severity
from domain.models import ProductionConstraint, Project
from persistence import active_project, repository as repo_mod
from persistence.agent_roster import agent_id
import config

SCRIPT = "INT. LIGHTHOUSE - NIGHT\n" * 40


def test_crisis_constraint_ids_are_scoped_to_their_project(repo):
    """Simulating a crisis on one film must not delete another's.

    Proven directly against the store: with the old fixed id, after two
    projects wrote "crisis_actor" the first had zero constraints.
    """
    from api.crisis import _crisis_id

    a, b = "aurora", "uploaded-film"
    for pid in (a, b):
        repo.put(
            repo_mod.CONSTRAINTS,
            ProductionConstraint(
                id=_crisis_id("crisis_actor", pid),
                project_id=pid,
                kind=ConstraintKind.ACTOR_AVAILABILITY,
                description=f"crisis for {pid}",
                severity=Severity.CRITICAL,
                discovered_by=AgentRole.PRODUCTION,
            ),
        )

    for pid in (a, b):
        rows = [
            c
            for c in repo.list(repo_mod.CONSTRAINTS, ProductionConstraint, project_id=pid)
            if c.id == _crisis_id("crisis_actor", pid)
        ]
        assert len(rows) == 1, f"{pid} lost its crisis to the other project"
        assert rows[0].description == f"crisis for {pid}"


def test_agent_ids_are_scoped_to_their_project():
    assert agent_id("a", AgentRole.FINANCE) != agent_id("b", AgentRole.FINANCE)


@pytest.mark.asyncio
async def test_removing_a_screenplay_actually_removes_it(repo):
    """The reported bug. Remove did nothing at all: the route was
    registered at "/api/script/" while the frontend called
    "/api/script", and even when reached it only reseeded the demo,
    which does nothing to the uploaded film in focus."""
    _apply_screenplay(SCRIPT, "my-film.txt")
    uploaded_id = active_project.current_project_id()
    assert repo.get(repo_mod.PROJECTS, uploaded_id, Project).screenplay_text

    await clear_script()

    assert active_project.current_project_id() == config.PROJECT_ID, (
        "focus did not return to the demo, so the screenplay still appears loaded"
    )
    status = await script_upload.script_status()
    assert status["has_screenplay"] is False


@pytest.mark.asyncio
async def test_removing_a_screenplay_does_not_destroy_the_project(repo):
    """Remove means "stop working on this", not "delete my analyses"."""
    _apply_screenplay(SCRIPT, "my-film.txt")
    uploaded_id = active_project.current_project_id()

    await clear_script()

    kept = repo.get(repo_mod.PROJECTS, uploaded_id, Project)
    assert kept is not None, "Remove deleted the user's film"
    assert kept.screenplay_text, "Remove wiped the film's screenplay"


def test_the_delete_route_is_registered_where_the_frontend_calls_it(repo):
    """A trailing-slash mismatch answers with a 307, and a browser will
    not follow a redirect on a CORS preflight, so the request never
    arrives. Asserting the exact path keeps that from silently
    returning."""
    paths = {
        (route.path, method)
        for route in script_upload.router.routes
        for method in getattr(route, "methods", set())
    }
    assert ("/api/script", "DELETE") in paths, (
        "the frontend calls DELETE /api/script; a slashed route 307s and the "
        "browser drops it"
    )


def test_a_run_orphaned_by_a_restart_is_closed_out_on_boot(repo):
    """A crash loses the in-memory "running" flag but leaves the row
    saying RUNNING for ever, so the UI shows an analysis in progress that
    nothing is working on. Seen on Render, where the container died the
    instant an analysis began and the run sat at status=running with an
    empty error."""
    from api.deps import _fail_runs_orphaned_by_a_restart
    from domain.enums import TaskStatus
    from domain.models import AnalysisRun
    from persistence.active_project import current_project_id

    stranded = AnalysisRun(
        project_id=current_project_id(),
        objective_text="lost to a restart",
        source_label="test",
        status=TaskStatus.RUNNING,
    )
    repo.put(repo_mod.RUNS, stranded)

    _fail_runs_orphaned_by_a_restart()

    after = repo.get(repo_mod.RUNS, stranded.id, AnalysisRun)
    assert after.status == TaskStatus.FAILED
    assert "restarted" in after.error
    assert after.finished_at is not None


def test_boot_recovery_leaves_finished_runs_alone(repo):
    from api.deps import _fail_runs_orphaned_by_a_restart
    from domain.enums import TaskStatus
    from domain.models import AnalysisRun
    from persistence.active_project import current_project_id

    done = AnalysisRun(
        project_id=current_project_id(),
        objective_text="already finished",
        source_label="test",
        status=TaskStatus.COMPLETED,
        summary="all good",
    )
    repo.put(repo_mod.RUNS, done)

    _fail_runs_orphaned_by_a_restart()

    after = repo.get(repo_mod.RUNS, done.id, AnalysisRun)
    assert after.status == TaskStatus.COMPLETED
    assert after.summary == "all good"

"""Agents must not be able to state a number the database cannot back.

The honesty principle is that every figure the UI shows corresponds to
real persisted state. Prompting alone does not achieve this, so the
runner cross-checks claims against storage after each run.
"""

from __future__ import annotations

import pytest

from domain.enums import EventType
from orchestration import runner as runner_mod
from persistence.active_project import current_project_id
from persistence import repository as repo_mod
from tools.schedule_tools import build_budget


def _warnings(repo, project_id):
    from domain.models import AgentEvent

    return [
        e
        for e in repo.list(repo_mod.EVENTS, AgentEvent, project_id=project_id)
        if e.type == EventType.TASK_FAILED
    ]


def test_a_budget_figure_with_no_saved_budget_is_flagged(repo):
    """The case that used to pass silently: the comparison required a
    stored value, so claiming a figure while persisting NOTHING was the
    one thing that raised no warning."""
    # The seed ships a budget, so remove it to reach the state an
    # uploaded screenplay is actually in: no budget row at all.
    repo.clear_collection(repo_mod.BUDGETS, current_project_id())

    runner_mod._verify_claims_against_state({"finance": {"projected_total": 41000}})

    warnings = _warnings(repo, current_project_id())
    assert warnings, "claiming a budget while saving none must be flagged"
    assert "never saved a budget" in warnings[0].message
    assert "41,000" in warnings[0].message


def test_a_budget_figure_that_disagrees_with_storage_is_flagged(repo):
    build_budget(
        line_items="cast | principal photography | 100000",
        total_approved=200000,
    )
    runner_mod._verify_claims_against_state({"finance": {"projected_total": 516560}})

    warnings = _warnings(repo, current_project_id())
    assert warnings
    assert "saved budget is" in warnings[0].message


def test_a_budget_figure_matching_storage_is_not_flagged(repo):
    """The guard must stay quiet when the agent was honest, or the
    warning becomes noise nobody reads."""
    build_budget(
        line_items="cast | principal photography | 100000",
        total_approved=200000,
    )
    runner_mod._verify_claims_against_state({"finance": {"projected_total": 100000}})

    assert not _warnings(repo, current_project_id())


def test_research_claiming_sources_it_never_saved_is_flagged(repo):
    runner_mod._verify_claims_against_state({"research": {"sources_found": 10}})

    warnings = _warnings(repo, current_project_id())
    assert warnings
    assert "nothing is citable" in warnings[0].message

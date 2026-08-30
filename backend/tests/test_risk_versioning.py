"""Risks belong to the analysis that raised them.

Every run re-derives risks from the same screenplay, so without scoping
they accumulate as near-duplicates. Measured on one five-scene short over
three runs: "Cliff Edge/Weather Safety for Scene 2", "Safety for Cliff
Edge Scene" and "Cliff Edge Safety" all present as separate rows, ten
risks in total, no two titles matching. Exact-match deduplication would
have caught none of them, and fuzzy matching on model-written prose is a
guess. Scoping to the run removes the need to compare text at all.
"""

from __future__ import annotations

import pytest

from api import projects as projects_api
from domain.models import ProductionRisk
from orchestration import runner as runner_mod
from persistence import repository as repo_mod
from persistence.active_project import current_project_id
from tools.project_tools import create_risk


def _risks(repo, include_superseded: bool = True) -> list[ProductionRisk]:
    rows = repo.list(repo_mod.RISKS, ProductionRisk, project_id=current_project_id())
    return rows if include_superseded else [r for r in rows if not r.superseded]


def _raise_risk_during(monkeypatch, run_id: str, title: str) -> None:
    """Raises a risk as though a given analysis run were in progress."""
    monkeypatch.setattr(runner_mod, "current_run_id", lambda: run_id)
    create_risk(title=title, description="d", severity="high", mitigation="m")


def test_a_risk_is_stamped_with_the_run_that_raised_it(repo, monkeypatch):
    _raise_risk_during(monkeypatch, "run-1", "Cliff Edge Safety")

    raised = [r for r in _risks(repo) if r.title == "Cliff Edge Safety"]
    assert raised and raised[0].run_id == "run-1"
    assert raised[0].superseded is False


def test_a_new_analysis_supersedes_the_previous_ones_risks(repo, monkeypatch):
    """The actual fix: three runs must not leave three copies."""
    _raise_risk_during(monkeypatch, "run-1", "Cliff Edge/Weather Safety for Scene 2")
    runner_mod._supersede_previous_risks("run-1")

    _raise_risk_during(monkeypatch, "run-2", "Safety for Cliff Edge Scene")
    runner_mod._supersede_previous_risks("run-2")

    _raise_risk_during(monkeypatch, "run-3", "Cliff Edge Safety")
    runner_mod._supersede_previous_risks("run-3")

    current = _risks(repo, include_superseded=False)
    assert [r.title for r in current] == ["Cliff Edge Safety"], (
        "three runs over the same film left more than one live assessment"
    )
    # Nothing is destroyed; the earlier assessments remain on record.
    assert len(_risks(repo)) >= 3


def test_a_run_that_raised_no_risks_supersedes_nothing(repo, monkeypatch):
    """A specialist that timed out must not silently wipe the previous
    assessment and leave the film looking risk-free."""
    _raise_risk_during(monkeypatch, "run-1", "Weather exposure")
    runner_mod._supersede_previous_risks("run-1")
    before = len(_risks(repo, include_superseded=False))

    retired = runner_mod._supersede_previous_risks("run-2-produced-nothing")

    assert retired == 0
    assert len(_risks(repo, include_superseded=False)) == before


def test_superseding_is_idempotent(repo, monkeypatch):
    _raise_risk_during(monkeypatch, "run-1", "A")
    runner_mod._supersede_previous_risks("run-1")
    _raise_risk_during(monkeypatch, "run-2", "B")

    first = runner_mod._supersede_previous_risks("run-2")
    second = runner_mod._supersede_previous_risks("run-2")

    assert first >= 1
    assert second == 0, "re-running retired rows that were already retired"


@pytest.mark.asyncio
async def test_the_overview_count_reflects_only_the_current_analysis(repo, monkeypatch):
    """The user-visible symptom: the sidebar badge read 10 for a
    five-scene film."""
    _raise_risk_during(monkeypatch, "run-1", "Old risk one")
    _raise_risk_during(monkeypatch, "run-1", "Old risk two")
    runner_mod._supersede_previous_risks("run-1")

    _raise_risk_during(monkeypatch, "run-2", "Current risk")
    runner_mod._supersede_previous_risks("run-2")

    overview = await projects_api.get_project(current_project_id())
    assert overview["counts"]["active_risks"] == 1
    assert overview["nav_counts"]["/risks"] == 1


@pytest.mark.asyncio
async def test_earlier_assessments_stay_retrievable(repo, monkeypatch):
    """Superseded, not deleted: the previous analysis is still on record."""
    _raise_risk_during(monkeypatch, "run-1", "Old risk")
    runner_mod._supersede_previous_risks("run-1")
    _raise_risk_during(monkeypatch, "run-2", "Current risk")
    runner_mod._supersede_previous_risks("run-2")

    current = await projects_api.list_risks(current_project_id())
    everything = await projects_api.list_risks(current_project_id(), include_superseded=True)

    assert [r["title"] for r in current] == ["Current risk"]
    assert "Old risk" in [r["title"] for r in everything]


@pytest.mark.asyncio
async def test_the_seeded_demo_risks_are_replaced_by_a_real_analysis(repo, monkeypatch):
    """Aurora ships two hand-authored risks. Once agents have assessed the
    film themselves, theirs are the current ones."""
    seeded = await projects_api.list_risks(current_project_id())
    assert len(seeded) == 2

    _raise_risk_during(monkeypatch, "run-1", "Agent-derived risk")
    runner_mod._supersede_previous_risks("run-1")

    current = await projects_api.list_risks(current_project_id())
    assert [r["title"] for r in current] == ["Agent-derived risk"]

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from domain.enums import ConstraintKind, IssueStatus, Severity
from domain.models import Budget, ContinuityIssue, ProductionConstraint, Project, Scene
from persistence import repository as repo_mod
from persistence.repository import Repository
from persistence.seed_aurora import PROJECT_ID, seed


@pytest.fixture
def repo(tmp_path):
    return Repository(tmp_path / "test.db")


@pytest.fixture
def seeded(repo):
    seed(repo)
    return repo


def test_round_trips_a_model_without_losing_fields(repo):
    scene = Scene(
        project_id="p1",
        number=14,
        heading="INT. WAREHOUSE - NIGHT",
        props=["briefcase", "phone"],
        complexity=80,
        depends_on_scene_numbers=[9, 22],
    )
    repo.put(repo_mod.SCENES, scene)

    loaded = repo.get(repo_mod.SCENES, scene.id, Scene)
    assert loaded is not None
    assert loaded.props == ["briefcase", "phone"]
    assert loaded.depends_on_scene_numbers == [9, 22]
    assert loaded.complexity == 80


def test_list_is_scoped_to_project(repo):
    repo.put(repo_mod.SCENES, Scene(project_id="p1", number=1, heading="A"))
    repo.put(repo_mod.SCENES, Scene(project_id="p2", number=1, heading="B"))

    assert len(repo.list(repo_mod.SCENES, Scene, project_id="p1")) == 1
    assert len(repo.list(repo_mod.SCENES, Scene, project_id="p2")) == 1
    assert len(repo.list(repo_mod.SCENES, Scene)) == 2


def test_seed_is_idempotent(repo):
    seed(repo)
    first = repo.count(repo_mod.SCENES, PROJECT_ID)
    seed(repo)
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == first


def test_force_reseed_restores_clean_state(seeded):
    # Simulate the demo being mutated, then reset.
    seeded.put(repo_mod.SCENES, Scene(project_id=PROJECT_ID, number=99, heading="JUNK"))
    assert seeded.count(repo_mod.SCENES, PROJECT_ID) == 48

    seed(seeded, force=True)
    assert seeded.count(repo_mod.SCENES, PROJECT_ID) == 47


def test_seeds_a_believable_film(seeded):
    project = seeded.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project is not None
    assert project.total_budget == 480_000.0

    assert seeded.count(repo_mod.SCENES, PROJECT_ID) == 47
    assert seeded.count(repo_mod.LOCATIONS, PROJECT_ID) == 5
    assert seeded.count(repo_mod.CHARACTERS, PROJECT_ID) == 5
    assert seeded.count(repo_mod.AGENTS, PROJECT_ID) == 7


# --- the five planted problems the crisis demo depends on ------------------


def test_planted_continuity_contradiction_exists(seeded):
    issues = seeded.list(repo_mod.CONTINUITY, ContinuityIssue, project_id=PROJECT_ID)
    marcus = next(i for i in issues if i.character_id == "ch_marcus")
    assert marcus.scene_number == 37
    assert marcus.severity == Severity.HIGH
    assert marcus.status == IssueStatus.OPEN


def test_planted_day7_collision_is_real(seeded):
    """The lead's unavailability and the waterfront hold must land on the
    same date, or the crisis demo has nothing genuine to resolve."""
    constraints = seeded.list(repo_mod.CONSTRAINTS, ProductionConstraint, project_id=PROJECT_ID)

    actor = next(c for c in constraints if c.kind == ConstraintKind.ACTOR_AVAILABILITY)
    location = next(c for c in constraints if c.kind == ConstraintKind.LOCATION_AVAILABILITY)

    assert "2026-09-07" in actor.detail["blocked_dates"]
    # Waterfront is held only through the 6th, so the 7th is unavailable too.
    assert location.detail["available_until"] == "2026-09-06"


def test_planted_weather_sensitive_scene_is_the_waterfront_night_exterior(seeded):
    scenes = seeded.list(repo_mod.SCENES, Scene, project_id=PROJECT_ID)
    scene32 = next(s for s in scenes if s.number == 32)
    assert scene32.weather_sensitive is True
    assert scene32.location_id == "loc_waterfront"
    assert scene32.time_of_day.value == "night"


def test_budget_leaves_a_thin_contingency(seeded):
    budget = seeded.get(repo_mod.BUDGETS, "bud_v1", Budget)
    assert budget is not None
    assert budget.is_estimate is True
    # Contingency must be small enough that an added day is a real decision.
    assert 0 < budget.contingency < 30_000
    assert 0.9 < budget.utilization < 1.0


def test_search_finds_memory_by_substring(seeded):
    from domain.models import MemoryItem

    hits = seeded.search(repo_mod.MEMORY, MemoryItem, PROJECT_ID, "vehicle")
    assert any("never owned a vehicle" in h.content for h in hits)


def test_replace_collections_and_put_really_rolls_back(repo):
    """Verifies the ATOMICITY claim itself, not a mock of it.

    Forces a failure part-way through the swap by handing it an item
    whose serialisation raises, and asserts the deletes were rolled back.
    Without a real transaction the scenes would already be gone.
    """
    from domain.models import Project

    repo.put_many(
        repo_mod.SCENES,
        [Scene(project_id="p1", number=n, heading=f"SCENE {n}") for n in range(1, 6)],
    )
    assert repo.count(repo_mod.SCENES, "p1") == 5

    class Exploding(Project):
        def model_dump_json(self, *args, **kwargs):  # type: ignore[override]
            raise RuntimeError("serialisation failed mid-transaction")

    bad = Exploding(id="p1", name="Bad")

    with pytest.raises(RuntimeError):
        repo.replace_collections_and_put("p1", (repo_mod.SCENES,), repo_mod.PROJECTS, bad)

    # The deletes must have been rolled back with the failed insert.
    assert repo.count(repo_mod.SCENES, "p1") == 5, "DELETEs were committed despite the failure"

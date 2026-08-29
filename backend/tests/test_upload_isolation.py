"""Uploading a script must not leave the demo film's data behind.

This is a regression test for a real bug: after uploading a screenplay,
Aurora's cast, budget, locations and constraints stayed in the database.
The specialists then analysed a genuine script against a different film's
production data. The Studio Director actually caught the contradiction on
its own and made it the top blocking issue, which is the right failure
mode but the wrong situation to be in.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from agents.ingest import persist_breakdown
from domain.models import Budget, CastMember, Character, Project, Scene
from persistence import repository as repo_mod
from persistence.seed_aurora import PROJECT_ID, seed


@pytest.fixture(autouse=True)
def repo(tmp_path, monkeypatch):
    from api import deps
    from persistence.repository import Repository

    r = Repository(tmp_path / "t.db")
    monkeypatch.setattr(deps, "_repo", r)
    seed(r)
    return r


def _simulate_upload(repo, text: str, name: str = "other-film.txt"):
    """Mirrors what api/script_upload.py does on a successful upload."""
    for collection in (
        repo_mod.SCENES, repo_mod.CHARACTERS, repo_mod.LOCATIONS, repo_mod.CAST,
        repo_mod.CREW, repo_mod.CONSTRAINTS, repo_mod.RISKS, repo_mod.CONTINUITY,
        repo_mod.BUDGETS, repo_mod.SCHEDULES, repo_mod.RESEARCH, repo_mod.MEMORY,
        repo_mod.REQUIREMENTS,
    ):
        repo.clear_collection(collection, PROJECT_ID)
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    project.screenplay_text = text
    project.screenplay_source_name = name
    project.screenplay_ingested = False
    project.is_demo = False
    project.name = name.rsplit(".", 1)[0]
    project.total_budget = 0.0
    repo.put(repo_mod.PROJECTS, project)
    return project


def test_seeded_demo_starts_with_aurora_data(repo):
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 47
    assert repo.count(repo_mod.CAST, PROJECT_ID) == 5
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.is_demo is True


def test_upload_clears_every_trace_of_the_demo_film(repo):
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    # None of the demo film's production data may survive.
    for collection in (
        repo_mod.SCENES, repo_mod.CHARACTERS, repo_mod.LOCATIONS,
        repo_mod.CAST, repo_mod.CONSTRAINTS, repo_mod.BUDGETS, repo_mod.CONTINUITY,
    ):
        assert repo.count(collection, PROJECT_ID) == 0, f"{collection} still holds demo data"

    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.is_demo is False
    assert "aurora" not in project.name.lower()
    # Aurora's budget must not be attributed to someone else's film.
    assert project.total_budget == 0.0
    assert project.has_production_data is False


def test_ingest_populates_scenes_and_characters_from_the_breakdown(repo):
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    result = persist_breakdown(
        {
            "title": "The Last Signal",
            "genre": "Thriller",
            "logline": "A radio operator hunts a vanishing broadcast.",
            "scenes": [
                {
                    "number": 1,
                    "heading": "INT. RADIO STATION - NIGHT",
                    "synopsis": "Vera listens to static.",
                    "int_ext": "INT",
                    "time_of_day": "night",
                    "character_names": ["Vera"],
                    "props": ["console"],
                    "complexity": 25,
                    "weather_sensitive": False,
                },
                {
                    "number": 2,
                    "heading": "EXT. LIGHTHOUSE - DAWN",
                    "synopsis": "They climb to the lamp room.",
                    "int_ext": "EXT",
                    "time_of_day": "dawn",
                    "character_names": ["Vera", "Daniel"],
                    "props": [],
                    "complexity": 70,
                    "weather_sensitive": True,
                },
            ],
            "characters": [
                {"name": "Vera", "description": "Radio operator.",
                 "established_facts": ["Has never learned to drive."]},
                {"name": "Daniel", "description": "Engineer.", "established_facts": []},
            ],
        }
    )

    assert result["persisted"] is True
    assert result["scenes"] == 2 and result["characters"] == 2

    scenes = repo.list(repo_mod.SCENES, Scene, project_id=PROJECT_ID)
    assert len(scenes) == 2
    lighthouse = next(s for s in scenes if s.number == 2)
    assert lighthouse.weather_sensitive is True
    assert lighthouse.int_ext.value == "EXT"
    assert lighthouse.time_of_day.value == "dawn"
    # Characters must be linked by id, not left as loose names.
    assert len(lighthouse.character_ids) == 2

    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.name == "The Last Signal"
    assert project.screenplay_ingested is True


def test_ingest_rejects_a_malformed_breakdown(repo):
    _simulate_upload(repo, "x" * 500)
    result = persist_breakdown({"scenes": "not a list"})
    assert result["persisted"] is False
    assert "invalid breakdown" in result["error"]


def test_reverting_to_demo_restores_aurora_completely(repo):
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 0

    seed(repo, force=True)  # what DELETE /api/script does

    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 47
    assert repo.count(repo_mod.CAST, PROJECT_ID) == 5
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.is_demo is True
    assert project.total_budget == 480_000.0
    # The planted problems the crisis demo needs must be back.
    assert repo.count(repo_mod.CONTINUITY, PROJECT_ID) == 1
    assert repo.count(repo_mod.CONSTRAINTS, PROJECT_ID) == 3


def test_ingest_agent_can_actually_read_the_screenplay():
    """Regression: the ingest agent was built with an output_schema but NO
    TOOLS, so it had no way to reach the uploaded script. Its instruction
    claimed the text was 'in the message you receive', but the message is
    the production objective. It returned 0 scenes and a literal 'null'
    title, and every downstream agent then correctly reported it had
    nothing to work with."""
    from agents.ingest import build_script_ingest_agent

    agent = build_script_ingest_agent()
    tool_names = [t.name for t in agent.tools]
    assert "get_screenplay_text" in tool_names, (
        "ingest agent cannot reach the screenplay without this tool"
    )


def test_null_title_does_not_rename_the_project(repo):
    """Regression: a model returning the string 'null' renamed the project
    to 'null'."""
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40, name="my-film.txt")

    persist_breakdown(
        {
            "title": "null",
            "genre": "none",
            "logline": "",
            "scenes": [{"number": 1, "heading": "INT. ROOM - DAY", "character_names": []}],
            "characters": [],
        }
    )

    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.name == "my-film"
    assert project.genre != "none"


def test_empty_breakdown_does_not_block_a_retry(repo):
    """If ingestion produced nothing, screenplay_ingested must stay False
    so the next run can try again rather than being locked out."""
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    persist_breakdown({"title": "", "scenes": [], "characters": []})

    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.screenplay_ingested is False


def test_ingest_creates_locations_so_scheduling_has_something_to_group_by(repo):
    """Regression: ingest produced scenes and characters but NO locations,
    so the Scheduling agent correctly refused to build a schedule and an
    uploaded script was useless past the analysis stage."""
    from domain.models import Location

    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    persist_breakdown(
        {
            "title": "The Lighthouse Signal",
            "locations": [
                {"name": "Radio Station", "is_interior": True},
                {"name": "Lighthouse", "is_interior": False},
            ],
            "scenes": [
                {"number": 1, "heading": "INT. RADIO STATION - NIGHT",
                 "location_name": "Radio Station", "character_names": []},
                {"number": 2, "heading": "EXT. LIGHTHOUSE - DAWN",
                 "location_name": "Lighthouse", "character_names": []},
            ],
            "characters": [],
        }
    )

    locations = repo.list(repo_mod.LOCATIONS, Location, project_id=PROJECT_ID)
    assert len(locations) == 2

    scenes = repo.list(repo_mod.SCENES, Scene, project_id=PROJECT_ID)
    # Every scene must be linked to a real location row.
    assert all(s.location_id for s in scenes)
    by_id = {l.id: l.name for l in locations}
    assert by_id[next(s for s in scenes if s.number == 2).location_id] == "Lighthouse"


def test_locations_are_derived_from_headings_when_the_agent_omits_them(repo):
    """The agent may return no locations. Scheduling must not be blocked
    by that, since sluglines already name the place."""
    from domain.models import Location

    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    persist_breakdown(
        {
            "title": "Fallback Test",
            "locations": [],  # agent gave none
            "scenes": [
                {"number": 1, "heading": "INT. RADIO STATION - NIGHT", "character_names": []},
                {"number": 2, "heading": "EXT. LIGHTHOUSE - LAMP ROOM - DAY", "character_names": []},
                {"number": 3, "heading": "EXT. LIGHTHOUSE - NIGHT", "character_names": []},
            ],
            "characters": [],
        }
    )

    names = sorted(l.name for l in repo.list(repo_mod.LOCATIONS, Location, project_id=PROJECT_ID))
    # Lighthouse sub-areas collapse to one location the unit travels to.
    assert names == ["Lighthouse", "Radio Station"]
    assert all(s.location_id for s in repo.list(repo_mod.SCENES, Scene, project_id=PROJECT_ID))


def test_uploaded_locations_carry_no_invented_rates(repo):
    """An uploaded script has no rate card. Day rates must stay at zero
    rather than being fabricated, so Finance reports honestly."""
    from domain.models import Location

    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)
    persist_breakdown(
        {
            "title": "Rates Test",
            "locations": [{"name": "Warehouse"}],
            "scenes": [{"number": 1, "heading": "INT. WAREHOUSE - DAY",
                        "location_name": "Warehouse", "character_names": []}],
            "characters": [],
        }
    )
    assert all(l.day_rate == 0.0 for l in repo.list(repo_mod.LOCATIONS, Location, project_id=PROJECT_ID))


def test_apply_screenplay_updates_project_and_clears_demo(repo):
    """Covers the shared path used by BOTH file upload and paste, so the
    two cannot drift apart."""
    from api.script_upload import _apply_screenplay

    result = _apply_screenplay("INT. ROOM - DAY\n" * 60, "The Last Signal")

    assert result["uploaded"] is True
    assert result["filename"] == "The Last Signal"

    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.name == "The Last Signal"
    assert project.is_demo is False
    assert project.total_budget == 0.0
    assert project.screenplay_source_name == "The Last Signal"
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 0


def test_a_failure_must_not_leave_the_project_gutted(repo, monkeypatch):
    """Regression: _apply_screenplay cleared the demo collections BEFORE
    updating the project, so an exception in the update left the app with
    no film at all and no way back. Observed for real - a stale variable
    name raised mid-function and destroyed the seeded data.

    Mutations that can fail must happen while the data is still intact.
    """
    from api import script_upload

    def explode(*args, **kwargs):
        # Fail during the swap itself, which is where the old code
        # destroyed data irrecoverably.
        raise RuntimeError("simulated failure while swapping in the screenplay")

    monkeypatch.setattr(repo, "replace_collections_and_put", explode)

    with pytest.raises(RuntimeError):
        script_upload._apply_screenplay("INT. ROOM - DAY\n" * 60, "Broken")

    monkeypatch.undo()
    # The film must still be here. The old ordering left scenes at 0.
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 47, (
        "a mid-write failure destroyed the project's scenes"
    )

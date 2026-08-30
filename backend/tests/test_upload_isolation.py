"""An uploaded script must never be analysed against another film's data.

Originally this was a regression test for Aurora's cast, budget,
locations and constraints surviving an upload, so the specialists
analysed a genuine script against the demo's production data. The Studio
Director caught the contradiction itself and made it the top blocking
issue, which is the right failure mode but the wrong situation.

The guarantee is unchanged; the mechanism is not. Uploads used to
overwrite the one project and delete its data to make room, which also
destroyed the previous film. Each screenplay is now its own project, so
isolation comes from scope: a new project never had another film's data
in reach. These tests therefore assert against the UPLOADED project,
and check that the demo is left standing rather than cleared.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

from agents.ingest import persist_breakdown
from domain.models import Budget, CastMember, Character, Project, Scene
from persistence import repository as repo_mod
from persistence.seed_aurora import PROJECT_ID, seed


# The `repo` fixture now lives in conftest.py, shared with the other
# suites rather than copied into each one.


def _simulate_upload(repo, text: str, name: str = "other-film.txt"):
    """Loads a screenplay through the REAL upload path.

    This previously hand-rolled a copy of what the endpoint does, and the
    copy drifted: it forgot to clear the genre, so a test asserting that
    an un-ingested project has no genre failed against a stale
    "Sci-fi thriller" the real code would have cleared. Calling the actual
    function removes the possibility of that divergence entirely.

    Returns the NEW project the upload created, which is also the one now
    in focus, so assertions land on the uploaded film rather than on the
    demo sitting untouched beside it.
    """
    from api.script_upload import _apply_screenplay

    _apply_screenplay(text, name)
    return repo.get(repo_mod.PROJECTS, uploaded_id(), Project)


def uploaded_id() -> str:
    """The project an upload just created and put in focus."""
    from persistence.active_project import current_project_id

    return current_project_id()


def test_seeded_demo_starts_with_aurora_data(repo):
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 47
    assert repo.count(repo_mod.CAST, PROJECT_ID) == 5
    project = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    assert project.is_demo is True


def test_an_uploaded_film_has_none_of_the_demos_production_data(repo):
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    # None of the demo film's production data may be in reach.
    for collection in (
        repo_mod.SCENES, repo_mod.CHARACTERS, repo_mod.LOCATIONS,
        repo_mod.CAST, repo_mod.CONSTRAINTS, repo_mod.BUDGETS, repo_mod.CONTINUITY,
    ):
        assert repo.count(collection, uploaded_id()) == 0, f"{collection} leaked into the upload"

    project = repo.get(repo_mod.PROJECTS, uploaded_id(), Project)
    assert project.is_demo is False
    assert "aurora" not in project.name.lower()
    # Aurora's budget must not be attributed to someone else's film.
    assert project.total_budget == 0.0
    assert project.has_production_data is False


def test_uploading_leaves_the_demo_standing(repo):
    """The old code achieved isolation by deleting the demo. That also
    destroyed any earlier film the user had analysed, which is why an
    upload now creates its own project instead."""
    _simulate_upload(repo, "INT. SOMEWHERE - DAY " * 40)

    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 47
    assert repo.count(repo_mod.CAST, PROJECT_ID) == 5
    assert repo.get(repo_mod.PROJECTS, PROJECT_ID, Project).is_demo is True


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

    scenes = repo.list(repo_mod.SCENES, Scene, project_id=uploaded_id())
    assert len(scenes) == 2
    lighthouse = next(s for s in scenes if s.number == 2)
    assert lighthouse.weather_sensitive is True
    assert lighthouse.int_ext.value == "EXT"
    assert lighthouse.time_of_day.value == "dawn"
    # Characters must be linked by id, not left as loose names.
    assert len(lighthouse.character_ids) == 2

    project = repo.get(repo_mod.PROJECTS, uploaded_id(), Project)
    assert project.name == "The Last Signal"
    assert project.screenplay_ingested is True


def test_ingest_rejects_a_malformed_breakdown(repo):
    _simulate_upload(repo, "x" * 500)
    result = persist_breakdown({"scenes": "not a list"})
    assert result["persisted"] is False
    assert "invalid breakdown" in result["error"]


def test_reseeding_restores_aurora_completely(repo):
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)
    # An upload no longer touches the demo, so clear it deliberately
    # to test what reset-demo actually has to rebuild.
    repo.clear_project(PROJECT_ID)
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 0

    seed(repo, force=True)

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

    project = repo.get(repo_mod.PROJECTS, uploaded_id(), Project)
    # The filename-derived placeholder survives, made readable: a model
    # returning the literal string "null" must not rename the project.
    assert project.name == "My Film"
    assert project.genre != "none"


def test_empty_breakdown_does_not_block_a_retry(repo):
    """If ingestion produced nothing, screenplay_ingested must stay False
    so the next run can try again rather than being locked out."""
    _simulate_upload(repo, "INT. SOMEWHERE - DAY\n" * 40)

    persist_breakdown({"title": "", "scenes": [], "characters": []})

    project = repo.get(repo_mod.PROJECTS, uploaded_id(), Project)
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

    locations = repo.list(repo_mod.LOCATIONS, Location, project_id=uploaded_id())
    assert len(locations) == 2

    scenes = repo.list(repo_mod.SCENES, Scene, project_id=uploaded_id())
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

    names = sorted(l.name for l in repo.list(repo_mod.LOCATIONS, Location, project_id=uploaded_id()))
    # Lighthouse sub-areas collapse to one location the unit travels to.
    assert names == ["Lighthouse", "Radio Station"]
    assert all(s.location_id for s in repo.list(repo_mod.SCENES, Scene, project_id=uploaded_id()))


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
    assert all(l.day_rate == 0.0 for l in repo.list(repo_mod.LOCATIONS, Location, project_id=uploaded_id()))


def test_apply_screenplay_creates_the_film_both_entry_points_share(repo):
    """Covers the shared path used by BOTH file upload and paste, so the
    two cannot drift apart."""
    from api.script_upload import _apply_screenplay

    result = _apply_screenplay("INT. ROOM - DAY\n" * 60, "The Last Signal")

    assert result["uploaded"] is True
    assert result["filename"] == "The Last Signal"

    project = repo.get(repo_mod.PROJECTS, result["project_id"], Project)
    assert project.name == "The Last Signal"
    assert project.is_demo is False
    assert project.total_budget == 0.0
    assert project.screenplay_source_name == "The Last Signal"
    assert repo.count(repo_mod.SCENES, project.id) == 0


def test_a_failed_upload_cannot_damage_an_existing_film(repo, monkeypatch):
    """Regression: _apply_screenplay cleared the demo collections BEFORE
    updating the project, so an exception mid-update left the app with no
    film at all and no way back. Observed for real, when a stale variable
    name raised and destroyed the seeded data.

    An upload no longer writes to an existing project at all, so a failure
    part-way through can only abandon a half-built new one. This asserts
    that directly: whatever goes wrong, the films already in the database
    are untouched."""
    from api import script_upload

    def explode(*args, **kwargs):
        raise RuntimeError("simulated failure part-way through creating the project")

    monkeypatch.setattr(script_upload, "seed_agents", explode)

    with pytest.raises(RuntimeError):
        script_upload._apply_screenplay("INT. ROOM - DAY " * 60, "Broken")

    monkeypatch.undo()
    assert repo.count(repo_mod.SCENES, PROJECT_ID) == 47, (
        "a failed upload damaged an existing film"
    )
    assert repo.get(repo_mod.PROJECTS, PROJECT_ID, Project).is_demo is True


def test_get_project_does_not_expose_the_filename_as_a_title(repo):
    """Regression: get_project dumped the raw model, so `name` (the real
    title) and `screenplay_source_name` (the uploaded filename) sat side
    by side with nothing distinguishing them. The Studio Director then
    referred to the film by its FILENAME in an executive summary, saying
    "a screenplay for 'The Last Signal'" when the ingested title was
    "The Lighthouse Signal"."""
    from tools.project_tools import get_project

    _simulate_upload(repo, "INT. ROOM - DAY\n" * 60, name="the-last-signal.txt")
    persist_breakdown(
        {
            "title": "The Lighthouse Signal",
            "genre": "Thriller",
            "scenes": [{"number": 1, "heading": "INT. ROOM - DAY", "character_names": []}],
            "characters": [],
        }
    )

    data = get_project()

    assert data["title"] == "The Lighthouse Signal"
    # The filename must still be available, but never as a bare name the
    # model could mistake for the title.
    assert "name" not in data
    assert data["source_file"] == "the-last-signal.txt"
    assert "NOT the film's title" in data["source_file_note"]


def test_get_project_flags_a_provisional_title_before_ingest(repo):
    """Before the screenplay is broken down the title is only a guess from
    the filename. The agents must be told, or they state it as fact."""
    from tools.project_tools import get_project

    _simulate_upload(repo, "INT. ROOM - DAY\n" * 60, name="untitled-draft.txt")

    data = get_project()
    assert "title_note" in data
    assert "provisional" in data["title_note"]
    assert data["genre"] is None


def test_demo_project_has_no_provisional_or_filename_noise(repo):
    """The bundled demo has a real title and no uploaded file, so neither
    caveat should appear and clutter the Director's context."""
    from tools.project_tools import get_project

    data = get_project()
    assert data["title"] == "Aurora"
    assert data["genre"] == "Sci-fi thriller"
    assert "source_file" not in data
    assert "title_note" not in data

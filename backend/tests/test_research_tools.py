"""Tests for the Parallel integration.

The important property under test is not "does search work" (that needs a
live key) but "does it refuse to invent sources". A research agent that
fabricates a plausible URL is worse than one that says it could not check,
so the failure paths get the most coverage here.
"""

from persistence.active_project import current_project_id
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest

import config
from domain.models import ResearchFinding
from persistence import repository as repo_mod
from tools import research_tools as rt


@pytest.fixture(autouse=True)
def isolated_repo(tmp_path, monkeypatch):
    """Point the shared repo at a temp DB and clear the research cache so
    tests cannot leak into each other."""
    from api import deps
    from persistence.repository import Repository

    monkeypatch.setattr(deps, "_repo", Repository(tmp_path / "t.db"))
    rt._cache.clear()
    yield


async def test_returns_error_and_no_sources_when_not_configured(monkeypatch):
    monkeypatch.setattr(config, "PARALLEL_API_KEY", "")

    result = await rt.research_topic("Filming permits for a working waterfront", "waterfront filming permit")

    assert "error" in result
    assert result["sources"] == []
    assert result["summary_inputs"] == []
    # Crucially: no fabricated fallback content.
    assert "PARALLEL_API_KEY" in result["error"]


async def test_rejects_empty_queries():
    assert "error" in await rt.research_topic("objective", "   ,  ,")


async def test_search_failure_is_reported_not_swallowed(monkeypatch):
    monkeypatch.setattr(config, "PARALLEL_API_KEY", "test-key")

    class Boom:
        async def search(self, **kwargs):
            raise RuntimeError("upstream 503")

    monkeypatch.setattr(rt, "_client", lambda: Boom())

    result = await rt.research_topic("Weather in September", "lagos september weather")
    assert "error" in result
    assert "upstream 503" in result["error"]
    assert result["sources"] == []


async def test_successful_search_maps_real_sources(monkeypatch):
    monkeypatch.setattr(config, "PARALLEL_API_KEY", "test-key")

    class Item:
        def __init__(self, url, title, excerpts):
            self.url = url
            self.title = title
            self.excerpts = excerpts
            self.publish_date = "2026-01-01"

    class Result:
        results = [
            Item("https://example.gov/permits", "Waterfront filming permits", ["Permits take 14 days."]),
            Item("https://example.org/weather", "September climate", ["Rain peaks in September."]),
        ]

    class FakeClient:
        async def search(self, **kwargs):
            assert kwargs["search_queries"], "queries must be passed through"
            return Result()

    monkeypatch.setattr(rt, "_client", lambda: FakeClient())

    result = await rt.research_topic("Permits and weather", "waterfront permits, september weather")

    assert result["result_count"] == 2
    assert result["sources"][0]["url"] == "https://example.gov/permits"
    assert any("Permits take 14 days" in s for s in result["summary_inputs"])


async def test_results_are_cached_so_reruns_do_not_burn_credits(monkeypatch):
    monkeypatch.setattr(config, "PARALLEL_API_KEY", "test-key")
    calls = {"n": 0}

    class Result:
        results = []

    class CountingClient:
        async def search(self, **kwargs):
            calls["n"] += 1
            return Result()

    monkeypatch.setattr(rt, "_client", lambda: CountingClient())

    await rt.research_topic("same objective", "same query")
    second = await rt.research_topic("same objective", "same query")

    assert calls["n"] == 1
    assert second["cached"] is True


def test_refuses_to_save_a_finding_with_no_sources():
    result = rt.save_research_finding(
        query="Waterfront suitability",
        summary="It is suitable.",
        source_urls="",
        source_titles="",
    )
    assert result["saved"] is False
    assert "at least one real source" in result["error"]


def test_saves_a_finding_with_real_sources():
    from api.deps import get_repo

    result = rt.save_research_finding(
        query="Waterfront permits",
        summary="Permits require 14 days notice.",
        source_urls="https://example.gov/permits",
        source_titles="Waterfront filming permits",
        risks="14 day lead time",
        suitability_score=78,
    )
    assert result["saved"] is True

    rows = get_repo().list(repo_mod.RESEARCH, ResearchFinding, project_id=current_project_id())
    assert len(rows) == 1
    assert rows[0].sources[0].url == "https://example.gov/permits"
    assert rows[0].suitability_score == 78


async def test_cache_hit_still_emits_an_event(monkeypatch):
    """Regression: a cache hit returned before emitting anything, so
    cached research was invisible in the activity log. A re-run then
    showed an agent summarising findings with no research events behind
    them, which is indistinguishable from fabrication."""
    import config
    from orchestration import events as events_mod

    monkeypatch.setattr(config, "PARALLEL_API_KEY", "test-key")

    class Item:
        url = "https://example.gov/permits"
        title = "Permits"
        excerpts = ["Permits take 14 days."]
        publish_date = None

    class Result:
        results = [Item()]

    class Client:
        async def search(self, **kwargs):
            return Result()

    monkeypatch.setattr(rt, "_client", lambda: Client())

    emitted: list[str] = []
    real_emit = events_mod.emit

    def spy(project_id, type, message, **kwargs):
        emitted.append(message)
        return real_emit(project_id, type, message, **kwargs)

    monkeypatch.setattr(rt.events, "emit", spy)

    await rt.research_topic("Permits", "waterfront permits")
    emitted.clear()

    second = await rt.research_topic("Permits", "waterfront permits")

    assert second["cached"] is True
    assert any("cached" in m.lower() for m in emitted), (
        "a cache hit produced no event, making the research invisible"
    )

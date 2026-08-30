"""Parallel-backed web research: the partner integration.

This is the Parallel track's hard requirement - the Search API must be
genuinely called at runtime, not referenced in a README. It is also the
one place Prime AI reaches outside its own database, which makes source
integrity the whole point of this module:

  - if Parallel is not configured, this fails LOUDLY and returns nothing.
    It never falls back to the model's own recollection dressed up as
    research, because a citation the user cannot click is worse than no
    citation at all.
  - every ResearchFinding persists the real URLs Parallel returned, so
    the UI can make sources inspectable.

Uses AsyncParallel rather than the sync client: these tools run inside
the agent's event loop, and a blocking HTTP call there would stall the
whole workflow, including the SSE stream feeding the live UI.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
import asyncio
from typing import Optional

from parallel import AsyncParallel

import config
from api.deps import get_repo
from domain.enums import AgentRole, EventType, MemoryKind
from domain.models import MemoryItem, ResearchFinding, ResearchSource
from orchestration import events
from persistence import repository as repo_mod

# Research is the slowest and most expensive thing the studio does, and
# the demo re-runs the same objective repeatedly. Cache on the exact
# query so a re-run is fast and does not burn credits, while a genuinely
# new question still hits the network.
_cache: dict[str, dict] = {}

_MAX_RESULTS_KEPT = 5
_MAX_EXCERPT_CHARS = 600


class ResearchUnavailable(RuntimeError):
    """Raised when Parallel is not configured. Deliberately not caught and
    turned into fake results."""


def _client() -> AsyncParallel:
    if not config.parallel_configured():
        raise ResearchUnavailable(
            "PARALLEL_API_KEY is not set, so external research cannot run. "
            "Set it in backend/.env (get a key at platform.parallel.ai)."
        )
    return AsyncParallel(api_key=config.PARALLEL_API_KEY)


async def research_topic(objective: str, queries: str) -> dict:
    """Researches a topic on the live web and returns real, citable sources.

    Use this for anything that depends on the outside world: location
    suitability, permit and filming regulations, weather patterns for a
    shooting window, transport access, or comparable productions. Do not
    use it for facts already in the project database - read those with the
    project tools instead.

    Args:
        objective: what you are trying to learn, in one sentence. This
            steers the search, so be specific about the production context.
        queries: one to three search queries, comma-separated.

    Returns:
        A dict with `summary_inputs` (the excerpts you should reason over)
        and `sources` (title and url for each). If research is
        unavailable, returns an `error` and NO results - report that
        honestly rather than answering from memory.
    """
    query_list = [q.strip() for q in queries.split(",") if q.strip()][:3]
    if not query_list:
        return {"error": "no queries supplied"}

    cache_key = f"{objective}||{'|'.join(query_list)}".lower()
    if cache_key in _cache:
        cached = dict(_cache[cache_key])
        cached["cached"] = True
        # Emit on the cache path too. Returning silently made cached
        # research completely invisible in the activity log, so a re-run
        # showed an agent summarising findings with no research events
        # behind them - indistinguishable from the agent making it up.
        events.emit(
            current_project_id(),
            EventType.RESEARCH_COMPLETED,
            f"Research (cached): {len(cached.get('sources', []))} sources for {objective[:80]}",
            actor=AgentRole.RESEARCH,
            tool_name="research_topic",
            detail={"cached": True, "result_count": cached.get("result_count", 0)},
        )
        return cached

    events.emit(
        current_project_id(),
        EventType.RESEARCH_REQUESTED,
        f"Researching: {objective[:110]}",
        actor=AgentRole.RESEARCH,
        tool_name="research_topic",
        detail={"queries": query_list},
    )

    try:
        client = _client()
    except ResearchUnavailable as exc:
        events.emit(
            current_project_id(),
            EventType.TASK_FAILED,
            f"Research unavailable: {exc}",
            actor=AgentRole.RESEARCH,
            tool_name="research_topic",
        )
        return {"error": str(exc), "sources": [], "summary_inputs": []}

    try:
        result = await asyncio.wait_for(
            client.search(
                objective=objective,
                search_queries=query_list,
                # 'advanced' is the documented default and the highest
                # quality mode, which matters because these results become
                # citations a user can click.
                #
                # Do NOT trust the SDK's type hint here: it declares
                # Literal['turbo','fast','basic','advanced'], but the live
                # API rejected 'base' with a 422 listing a different and
                # longer set of valid modes. Verified against the real
                # endpoint, not the stub.
                mode="advanced",
                max_chars_total=6000,
            ),
            timeout=45.0,
        )
    except asyncio.TimeoutError:
        events.emit(
            current_project_id(),
            EventType.TASK_FAILED,
            "Research timed out after 45s.",
            actor=AgentRole.RESEARCH,
            tool_name="research_topic",
        )
        return {"error": "research timed out", "sources": [], "summary_inputs": []}
    except Exception as exc:
        events.emit(
            current_project_id(),
            EventType.TASK_FAILED,
            f"Research failed: {type(exc).__name__}: {exc}",
            actor=AgentRole.RESEARCH,
            tool_name="research_topic",
        )
        return {"error": f"research failed: {exc}", "sources": [], "summary_inputs": []}

    sources: list[dict] = []
    summary_inputs: list[str] = []
    for item in (result.results or [])[:_MAX_RESULTS_KEPT]:
        excerpt = " ".join(item.excerpts or [])[:_MAX_EXCERPT_CHARS]
        sources.append(
            {
                "title": item.title or item.url,
                "url": item.url,
                "publish_date": item.publish_date,
            }
        )
        if excerpt:
            summary_inputs.append(f"[{item.title or item.url}] {excerpt}")

    payload = {
        "objective": objective,
        "queries": query_list,
        "sources": sources,
        "summary_inputs": summary_inputs,
        "result_count": len(sources),
        "cached": False,
    }
    _cache[cache_key] = payload

    events.emit(
        current_project_id(),
        EventType.RESEARCH_COMPLETED,
        f"Research complete: {len(sources)} sources for {objective[:80]}",
        actor=AgentRole.RESEARCH,
        tool_name="research_topic",
        detail={"result_count": len(sources)},
    )
    return payload


def save_research_finding(
    query: str,
    summary: str,
    source_urls: str,
    source_titles: str,
    pros: str = "",
    risks: str = "",
    suitability_score: Optional[int] = None,
    related_location_id: str = "",
) -> dict:
    """Persists a research conclusion together with the sources that back it.

    Only call this with URLs that research_topic actually returned. A
    finding without real sources must not be saved.

    Args:
        query: what was researched.
        summary: your conclusion, in two or three sentences.
        source_urls: comma-separated URLs, exactly as returned by research_topic.
        source_titles: comma-separated titles, in the same order as the URLs.
        pros: comma-separated supporting points.
        risks: comma-separated risks or caveats.
        suitability_score: 0-100 if scoring a location's suitability.
        related_location_id: the location id this concerns, if any.
    """
    urls = [u.strip() for u in source_urls.split(",") if u.strip()]
    titles = [t.strip() for t in source_titles.split(",") if t.strip()]

    if not urls:
        return {
            "saved": False,
            "error": "refused: a research finding must cite at least one real source URL",
        }

    sources = [
        ResearchSource(title=titles[i] if i < len(titles) else urls[i], url=urls[i])
        for i in range(len(urls))
    ]

    finding = ResearchFinding(
        project_id=current_project_id(),
        query=query,
        summary=summary,
        sources=sources,
        suitability_score=suitability_score,
        pros=[p.strip() for p in pros.split(",") if p.strip()],
        risks=[r.strip() for r in risks.split(",") if r.strip()],
        related_location_id=related_location_id or None,
    )
    repo = get_repo()
    repo.put(repo_mod.RESEARCH, finding)
    repo.put(
        repo_mod.MEMORY,
        MemoryItem(
            project_id=current_project_id(),
            kind=MemoryKind.RESEARCH_FINDING,
            key=f"research.{finding.id}",
            content=f"{query}: {summary}",
            source_agent=AgentRole.RESEARCH,
        ),
    )

    events.emit(
        current_project_id(),
        EventType.RESEARCH_COMPLETED,
        f"Finding saved: {query[:90]} ({len(sources)} sources)",
        actor=AgentRole.RESEARCH,
        tool_name="save_research_finding",
        detail={"finding_id": finding.id, "source_count": len(sources)},
    )
    return {"saved": True, "id": finding.id, "source_count": len(sources)}

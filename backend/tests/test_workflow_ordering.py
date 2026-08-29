"""The screenplay must reach the database BEFORE the agents that read it.

This pins the bug that made uploaded screenplays useless past the analysis
stage. An LlmAgent returns its structured result through session state
rather than as a node output event, so the runner could not see the
breakdown until the whole graph had finished and only persisted it then.
Observed on a real upload: scheduling ran at 07:17:28, finance at
07:17:36, the Director synthesised at 07:17:55, and the scenes were not
written until 07:18:06. All three read an empty database and truthfully
reported "no scenes or locations were provided".

These tests assert the graph SHAPE, not agent behaviour, so they run in
milliseconds and need no model calls.
"""

from __future__ import annotations

from orchestration.workflow import build_production_workflow


def _edges(workflow):
    return [(_name(e.from_node), _name(e.to_node)) for e in workflow.edges]


def _name(node) -> str:
    return getattr(node, "name", str(node))


def _reaches(edges, start: str, target: str) -> bool:
    """True if `target` is downstream of `start`."""
    seen, stack = set(), [start]
    while stack:
        current = stack.pop()
        for src, dst in edges:
            if src == current and dst not in seen:
                if dst == target:
                    return True
                seen.add(dst)
                stack.append(dst)
    return False


def test_persistence_is_a_node_in_the_graph():
    """If this disappears, the write silently moves back to after the run."""
    workflow = build_production_workflow()
    names = {n for edge in _edges(workflow) for n in edge}
    assert "persist_breakdown" in names


def test_breakdown_is_persisted_before_every_agent_that_reads_it():
    """The whole point. Each of these agents queries scenes or locations,
    so each must run strictly downstream of the write."""
    edges = _edges(build_production_workflow())
    for reader in ("creative", "production", "research", "scheduling", "finance", "director_synthesis"):
        assert _reaches(edges, "persist_breakdown", reader), (
            f"{reader} is not downstream of persist_breakdown, so it will "
            f"read an empty database and report having no scenes"
        )


def test_persistence_runs_after_ingest_produces_the_breakdown():
    """It can only write what ingest has already returned."""
    edges = _edges(build_production_workflow())
    assert ("script_ingest", "persist_breakdown") in edges
    assert not _reaches(edges, "persist_breakdown", "script_ingest")


def test_ingest_no_longer_feeds_the_specialists_directly():
    """A leftover ingest -> specialist edge would let a specialist start
    before the write, reintroducing the race."""
    edges = _edges(build_production_workflow())
    for reader in ("creative", "production", "research"):
        assert ("script_ingest", reader) not in edges

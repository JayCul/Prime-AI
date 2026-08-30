"""Executes an objective through the workflow graph.

Translates ADK's raw event stream into Prime AI domain events, so the
Activity timeline and the live panel show meaningful production language
("Creative Agent analysing screenplay") rather than framework internals.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Optional

from google.adk.runners import InMemoryRunner
from google.genai import types

import config
from api.deps import get_repo
from domain.enums import AgentRole, AgentStatus, EventType, TaskStatus
from domain.models import AgentInfo, AnalysisRun, Objective
from orchestration import events, resilient
from orchestration.workflow import build_production_workflow
from persistence import repository as repo_mod

APP_NAME = "prime_ai"
USER_ID = "producer"

# Hard ceiling on a whole run, from config so it is tunable per
# deployment. Without this, a single agent stuck in a tool-call loop hangs
# the graph forever AND permanently blocks every future run via the
# _running guard - observed in testing: a run stalled mid-Creative and sat
# there for 22 minutes with no error and no way out short of restarting
# the process.
RUN_TIMEOUT_SECONDS = config.RUN_TIMEOUT_SECONDS



def _readable_agent(agent_name: str) -> str:
    """"finance_agent" -> "Finance". Used in text a producer reads."""
    return agent_name.replace("_agent", "").replace("_", " ").strip().title()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)

# Maps workflow node names to the agent role and the human-readable
# language the UI should show while that node runs.
_NODE_META: dict[str, tuple[AgentRole, str]] = {
    "director_planner": (AgentRole.STUDIO_DIRECTOR, "Interpreting objective and planning delegation"),
    "creative": (AgentRole.CREATIVE, "Analysing screenplay"),
    "script_ingest": (AgentRole.CREATIVE, "Breaking down the uploaded screenplay"),
    "production": (AgentRole.PRODUCTION, "Deriving production requirements"),
    "research": (AgentRole.RESEARCH, "Researching locations, permits and conditions"),
    "scheduling": (AgentRole.SCHEDULING, "Building the shooting schedule"),
    "finance": (AgentRole.FINANCE, "Costing the production"),
    "continuity": (AgentRole.CONTINUITY, "Checking continuity against established facts"),
    "recovery_director": (AgentRole.STUDIO_DIRECTOR, "Comparing recovery strategies"),
    "replan_done": (AgentRole.STUDIO_DIRECTOR, "Collecting re-plan results"),
    "analysis_done": (AgentRole.STUDIO_DIRECTOR, "Collecting specialist findings"),
    "director_synthesis": (AgentRole.STUDIO_DIRECTOR, "Synthesising production readiness"),
}

# Where each LlmAgent node's structured result lands in session state
# (its `output_key`). See the note in run_objective.
_OUTPUT_KEYS: dict[str, str] = {
    "director_planner": "director_plan",
    "creative": "creative_brief",
    "script_ingest": "script_breakdown",
    "production": "production_requirements",
    "research": "research_report",
    "scheduling": "schedule_plan",
    "finance": "finance_report",
    "continuity": "continuity_report",
    "recovery_director": "recovery_plan",
    "director_synthesis": "readiness_assessment",
}

_running = False
_current_task: "asyncio.Task | None" = None
_current_run_id: Optional[str] = None


def is_running() -> bool:
    return _running


def current_run_id() -> Optional[str]:
    return _current_run_id


def register_task(task: "asyncio.Task") -> None:
    """Lets the API cancel an in-flight run."""
    global _current_task
    _current_task = task


async def cancel_current() -> bool:
    """Cancels a running objective so the studio is usable again without
    restarting the backend."""
    global _current_task
    if _current_task is None or _current_task.done():
        _force_idle("cancelled")
        return False
    _current_task.cancel()
    return True


def _force_idle(reason: str) -> None:
    """Last-resort unstick. Always leaves the app usable."""
    global _running, _current_task, _current_run_id
    _reset_all_agents()
    if _current_run_id:
        repo = get_repo()
        run = repo.get(repo_mod.RUNS, _current_run_id, AnalysisRun)
        if run and run.status == TaskStatus.RUNNING:
            run.status = TaskStatus.FAILED
            run.error = reason
            run.finished_at = _utcnow()
            repo.put(repo_mod.RUNS, run)
    _running = False
    _current_task = None
    _current_run_id = None


def _mark_node_complete(role: AgentRole, activity: str, node_name: str, output: Any) -> None:
    repo = get_repo()
    _set_agent_status(role, AgentStatus.ONLINE, activity)

    agents = repo.list(repo_mod.AGENTS, AgentInfo, project_id=current_project_id())
    agent = next((a for a in agents if a.role == role), None)
    if agent:
        agent.tasks_completed += 1
        repo.put(repo_mod.AGENTS, agent)

    events.emit(
        current_project_id(),
        _completion_event_type(node_name),
        _completion_message(node_name, output),
        actor=role,
        detail={"node": node_name},
    )


def _persist_ingest(output: Any) -> None:
    """Writes an ingested screenplay into project state.

    Guarded: ingestion only applies to an uploaded script that has not
    been broken down yet. Running it against the bundled demo would
    replace hand-authored Aurora scenes (and the planted problems the
    crisis demo depends on) with a model's re-derivation of them.
    """
    from agents.ingest import persist_breakdown
    from domain.models import Project

    if not isinstance(output, dict):
        return

    project = get_repo().get(repo_mod.PROJECTS, current_project_id(), Project)
    if project is None or project.is_demo or project.screenplay_ingested:
        return

    result = persist_breakdown(output)
    if not result.get("persisted"):
        events.emit(
            current_project_id(),
            EventType.TASK_FAILED,
            f"Could not break down the screenplay: {result.get('error')}",
            actor=AgentRole.CREATIVE,
        )


def _supersede_previous_risks(run_id: str) -> int:
    """Retires the previous analysis's risks once this one has replaced
    them.

    Every analysis re-derives risks from the same screenplay, so without
    this they pile up as near-duplicates: three runs over one short film
    produced "Cliff Edge/Weather Safety for Scene 2", "Safety for Cliff
    Edge Scene" and "Cliff Edge Safety" as three rows. No two titles
    matched, so no amount of exact-match deduplication would have caught
    it, and fuzzy title matching on model-written prose is a guess.
    Scoping them to the run that raised them needs no similarity
    heuristic at all.

    Only runs when THIS run actually raised risks. A run where Production
    timed out must not silently wipe the previous assessment and leave
    the film looking risk-free.
    """
    from domain.models import ProductionRisk

    repo = get_repo()
    rows = repo.list(repo_mod.RISKS, ProductionRisk, project_id=current_project_id())

    raised_now = [r for r in rows if r.run_id == run_id]
    if not raised_now:
        return 0

    retired = 0
    for risk in rows:
        if risk.run_id == run_id or risk.superseded:
            continue
        risk.superseded = True
        repo.put(repo_mod.RISKS, risk)
        retired += 1
    return retired


def _verify_claims_against_state(outputs: dict) -> None:
    """Cross-checks what agents CLAIMED against what they actually wrote.

    The honesty principle (brief S31) is that a UI claim must correspond
    to real state. Prompting alone does not guarantee it: observed on a
    real run, Finance reported "projected to cost $516,560, exceeding the
    approved budget" while the stored budget was still the untouched
    seed at $452,700, because it never called build_budget. The UI and
    the agent then disagreed, silently.

    Rather than trust the instruction, detect the divergence and say so.
    A visible warning is far better than a confident wrong number.
    """
    from domain.models import Budget, ResearchFinding

    repo = get_repo()

    finance = outputs.get("finance")
    if isinstance(finance, dict):
        claimed = finance.get("projected_total")
        budgets = repo.list(repo_mod.BUDGETS, Budget, project_id=current_project_id())
        current = next((b for b in budgets if not b.superseded), None)
        stored = current.projected if current else None
        if claimed:
            if stored is None:
                # No budget row exists at all. This slipped through for a
                # long time because the comparison below required a
                # stored value to compare against, so the WORST case -
                # a confident figure backed by nothing - was the one case
                # that raised no warning. Observed: Finance said "around
                # $41,000" and the Director reported "a preliminary
                # budget has been drafted" while the Budget page was
                # empty.
                events.emit(
                    current_project_id(),
                    EventType.TASK_FAILED,
                    f"Finance reported ${float(claimed):,.0f} but never saved a budget, "
                    f"so no figure is backed by stored line items. Treat it as an "
                    f"unverified estimate, not a drafted budget.",
                    actor=AgentRole.FINANCE,
                    detail={"claimed": claimed, "stored": None},
                )
            # Tolerate rounding, not a different answer.
            elif abs(float(claimed) - float(stored)) > 1.0:
                events.emit(
                    current_project_id(),
                    EventType.TASK_FAILED,
                    f"Finance reported ${float(claimed):,.0f} but the saved budget is "
                    f"${float(stored):,.0f}. The figure was not persisted, so the saved "
                    f"budget is authoritative.",
                    actor=AgentRole.FINANCE,
                    detail={"claimed": claimed, "stored": stored},
                )

    research = outputs.get("research")
    if isinstance(research, dict) and not research.get("unavailable"):
        claimed_sources = research.get("sources_found") or 0
        saved = repo.count(repo_mod.RESEARCH, current_project_id())
        if claimed_sources and saved == 0:
            events.emit(
                current_project_id(),
                EventType.TASK_FAILED,
                f"Research reported {claimed_sources} sources but saved no findings, so "
                f"nothing is citable. Treat the research summary as unverified.",
                actor=AgentRole.RESEARCH,
                detail={"claimed_sources": claimed_sources, "saved": saved},
            )


def _reset_all_agents() -> None:
    """No agent may be left showing 'working' after a run ends, however it
    ended. A stuck spinner is a lie about what the system is doing."""
    repo = get_repo()
    for agent in repo.list(repo_mod.AGENTS, AgentInfo, project_id=current_project_id()):
        if agent.status == AgentStatus.WORKING:
            agent.status = AgentStatus.ONLINE
            repo.put(repo_mod.AGENTS, agent)


def _node_name(event: Any) -> Optional[str]:
    """ADK reports node paths like 'prime_ai_production@1/creative@1'."""
    info = getattr(event, "node_info", None)
    path = getattr(info, "path", None) if info else None
    if not path:
        return None
    leaf = path.split("/")[-1]
    return leaf.split("@")[0]


def _set_agent_status(role: AgentRole, status: AgentStatus, last_action: str = "") -> None:
    repo = get_repo()
    agents = repo.list(repo_mod.AGENTS, AgentInfo, project_id=current_project_id())
    agent = next((a for a in agents if a.role == role), None)
    if agent is None:
        return
    agent.status = status
    if last_action:
        agent.last_action = last_action
    if status == AgentStatus.ONLINE and agent.current_task_id:
        agent.current_task_id = None
    repo.put(repo_mod.AGENTS, agent)


async def run_recovery(
    objective_text: str = "A production disruption has occurred. Re-plan the schedule, re-cost it, and recommend a recovery.",
) -> dict:
    """Runs the shorter crisis-recovery graph."""
    from orchestration.workflow import build_recovery_workflow

    return await run_objective(
        objective_text,
        source_label="Crisis recovery",
        graph_builder=build_recovery_workflow,
    )


async def run_objective(
    objective_text: str,
    source_label: str = "Project Aurora (demo)",
    graph_builder=None,
) -> dict:
    """Runs one objective end to end. Returns the final assessment."""
    global _running, _current_run_id, _current_task
    if _running:
        return {"error": "an objective is already running"}
    _running = True

    repo = get_repo()
    run = AnalysisRun(
        project_id=current_project_id(), objective_text=objective_text, source_label=source_label
    )
    repo.put(repo_mod.RUNS, run)
    _current_run_id = run.id

    resilient.reset()  # a crashed run must not leak its timeouts into this one
    objective = Objective(project_id=current_project_id(), text=objective_text, status=TaskStatus.RUNNING)
    repo.put(repo_mod.OBJECTIVES, objective)

    events.emit(
        current_project_id(),
        EventType.OBJECTIVE_RECEIVED,
        f"Studio Director received objective: {objective_text}",
        actor=AgentRole.STUDIO_DIRECTOR,
    )

    started = time.monotonic()
    outputs: dict[str, Any] = {}
    seen_started: set[str] = set()

    try:
        workflow = (graph_builder or build_production_workflow)()
        runner = InMemoryRunner(node=workflow, app_name=APP_NAME)
        session_id = f"obj_{objective.id}"
        await runner.session_service.create_session(
            app_name=APP_NAME, user_id=USER_ID, session_id=session_id
        )

        async def _consume() -> None:
            async for event in runner.run_async(
                user_id=USER_ID,
                session_id=session_id,
                new_message=types.Content(role="user", parts=[types.Part(text=objective_text)]),
            ):
                name = _node_name(event)
                if not name:
                    continue

                # persist_breakdown is a plain database write, not an
                # agent. It emits its own precise event ("Script broken
                # down: N scenes...") from inside persist_breakdown, so
                # it gets recorded but not narrated a second time. It is
                # tracked here so the post-run pass can tell whether the
                # breakdown already reached the database.
                if name == "persist_breakdown":
                    persisted = getattr(event, "output", None)
                    if persisted is not None:
                        outputs[name] = persisted
                    continue

                if name not in _NODE_META:
                    continue
                role, activity = _NODE_META[name]

                # ADK emits the completion event for a node; we synthesise the
                # "started" moment the first time we see that node so the UI
                # can show work in progress rather than only results.
                if name not in seen_started:
                    seen_started.add(name)
                    _set_agent_status(role, AgentStatus.WORKING, activity)
                    events.emit(
                        current_project_id(),
                        EventType.TASK_STARTED,
                        f"{role.value.replace('_', ' ').title()}: {activity}",
                        actor=role,
                        detail={"node": name},
                    )

                output = getattr(event, "output", None)
                if output is None:
                    continue

                outputs[name] = output
                _mark_node_complete(role, activity, name, output)

        # The hard ceiling. A hung agent must not be able to wedge the
        # studio permanently; partial results collected so far are still
        # used below, so a timeout degrades rather than loses everything.
        try:
            await asyncio.wait_for(_consume(), timeout=RUN_TIMEOUT_SECONDS)
        except asyncio.TimeoutError:
            events.emit(
                current_project_id(),
                EventType.TASK_FAILED,
                f"Run exceeded {int(RUN_TIMEOUT_SECONDS)}s and was stopped. Partial results kept.",
                actor=AgentRole.STUDIO_DIRECTOR,
            )

        # LlmAgent-backed nodes deliver their structured result through
        # `output_key` into session state, NOT as a node output event -
        # only the JoinNode surfaced an event output. Without this, the
        # specialists' briefs and the readiness assessment were silently
        # lost (observed: tasks_completed stuck at 0 and no readiness
        # figure), so read session state as the authoritative source and
        # treat event outputs as a supplement.
        session = await runner.session_service.get_session(
            app_name=APP_NAME, user_id=USER_ID, session_id=session_id
        )
        state = dict(session.state) if session else {}

        for node_name, key in _OUTPUT_KEYS.items():
            value = state.get(key)
            if value is None or node_name in outputs:
                continue
            outputs[node_name] = value
            if node_name == "script_ingest" and "persist_breakdown" not in outputs:
                # Safety net only. The persist_breakdown NODE owns this
                # now, because persisting here happens after the whole
                # graph has run - far too late for the specialists that
                # need the scenes. This branch covers the case where that
                # node did not execute at all, so an ingested screenplay
                # still reaches the database rather than being lost.
                _persist_ingest(value)
            role, activity = _NODE_META[node_name]
            _mark_node_complete(role, activity, node_name, value)

        _verify_claims_against_state(outputs)
        _supersede_previous_risks(run.id)

        # Which specialists ran out of time. A timeout no longer aborts
        # the objective, so the run reaches this point with real results
        # from everyone else - but a partial analysis that does not say it
        # is partial is worse than one that failed outright, so this is
        # carried into the run record and the blocking issues.
        timed_out = resilient.timed_out_agents()

        assessment = outputs.get("director_synthesis") or {}
        plan = outputs.get("director_planner") or {}

        objective.status = TaskStatus.COMPLETED
        objective.plan_summary = str(plan.get("objective_restated", "")) if isinstance(plan, dict) else ""
        repo.put(repo_mod.OBJECTIVES, objective)

        duration_ms = int((time.monotonic() - started) * 1000)

        run.status = TaskStatus.COMPLETED
        run.finished_at = _utcnow()
        run.duration_ms = duration_ms
        run.agents_run = sorted(seen_started)
        if isinstance(assessment, dict):
            run.readiness_percent = assessment.get("readiness_percent")
            run.summary = str(assessment.get("summary", ""))
            issues = assessment.get("blocking_issues") or []
            run.blocking_issues = [str(i) for i in issues if isinstance(i, (str, int))]

        if timed_out:
            # First, because it qualifies everything else in the report.
            run.blocking_issues = [
                f"{_readable_agent(name)} ran out of time and did not report. "
                f"This assessment is based on partial analysis."
                for name in timed_out
            ] + run.blocking_issues
            events.emit(
                current_project_id(),
                EventType.TASK_FAILED,
                f"Analysis completed WITHOUT {', '.join(_readable_agent(n) for n in timed_out)}. "
                f"Everything else ran; treat those sections as incomplete.",
                actor=AgentRole.STUDIO_DIRECTOR,
                detail={"timed_out": timed_out},
            )

        repo.put(repo_mod.RUNS, run)
        events.emit(
            current_project_id(),
            EventType.OBJECTIVE_COMPLETED,
            "Studio Director completed the objective.",
            actor=AgentRole.STUDIO_DIRECTOR,
            duration_ms=duration_ms,
        )

        return {"objective_id": objective.id, "plan": plan, "assessment": assessment, "duration_ms": duration_ms}

    except asyncio.CancelledError:
        run.status = TaskStatus.FAILED
        run.error = "Cancelled by user"
        run.finished_at = _utcnow()
        repo.put(repo_mod.RUNS, run)
        objective.status = TaskStatus.FAILED
        repo.put(repo_mod.OBJECTIVES, objective)
        events.emit(
            current_project_id(),
            EventType.TASK_FAILED,
            "Run cancelled by user.",
            actor=AgentRole.STUDIO_DIRECTOR,
        )
        raise

    except Exception as exc:  # surfaced, never silently swallowed
        run.status = TaskStatus.FAILED
        run.error = str(exc)
        run.finished_at = _utcnow()
        repo.put(repo_mod.RUNS, run)
        objective.status = TaskStatus.FAILED
        repo.put(repo_mod.OBJECTIVES, objective)
        events.emit(
            current_project_id(),
            EventType.TASK_FAILED,
            f"Objective failed: {exc}",
            actor=AgentRole.STUDIO_DIRECTOR,
            detail={"error": str(exc)},
        )
        raise
    finally:
        _reset_all_agents()
        _running = False
        _current_task = None
        _current_run_id = None


def _completion_event_type(node_name: str) -> EventType:
    return {
        "director_planner": EventType.PLAN_CREATED,
        "creative": EventType.SCREENPLAY_ANALYZED,
        "production": EventType.PRODUCTION_REQUIREMENTS_READY,
        "research": EventType.RESEARCH_COMPLETED,
        "scheduling": EventType.SCHEDULE_GENERATED,
        "finance": EventType.BUDGET_UPDATED,
        "script_ingest": EventType.SCREENPLAY_ANALYZED,
        "continuity": EventType.CONTINUITY_ALERT_CREATED,
        "recovery_director": EventType.SCHEDULE_REPLAN_REQUESTED,
    }.get(node_name, EventType.TASK_COMPLETED)


def _completion_message(node_name: str, output: Any) -> str:
    if not isinstance(output, dict):
        return f"{node_name} completed."

    if node_name == "director_planner":
        tasks = output.get("tasks") or []
        names = ", ".join(str(t.get("agent", "?")) for t in tasks if isinstance(t, dict))
        return f"Plan created: {len(tasks)} tasks delegated ({names})." if tasks else "Plan created."

    if node_name == "creative":
        return output.get("summary") or "Screenplay analysis complete."

    if node_name == "production":
        return output.get("summary") or "Production requirements ready."

    if node_name == "scheduling":
        days = output.get("shooting_days")
        base = output.get("summary") or "Schedule built."
        return f"{base} ({days} shooting days)" if days else base

    if node_name == "finance":
        total = output.get("projected_total")
        base = output.get("summary") or "Budget estimated."
        return f"{base} (${total:,.0f} projected, estimate)" if total else base

    if node_name == "continuity":
        n = output.get("issues_found", 0)
        return output.get("summary") or (f"Continuity check complete: {n} issues." if n else "Continuity check complete: no contradictions found.")

    if node_name == "recovery_director":
        rec = output.get("recommendation") or "Recovery plan ready."
        if output.get("decision_proposed"):
            return f"{rec} Awaiting human approval."
        return rec

    if node_name == "script_ingest":
        return output.get("summary") or "Screenplay broken down."

    if node_name == "continuity":
        n = output.get("issues_found", 0)
        if output.get("summary"):
            return output["summary"]
        return f"Continuity check complete: {n} issues." if n else "Continuity check complete: no contradictions found."

    if node_name == "recovery_director":
        recommendation = output.get("recommendation") or "Recovery plan ready."
        if output.get("decision_proposed"):
            return f"{recommendation} Awaiting human approval."
        return recommendation

    if node_name == "research":
        if output.get("unavailable"):
            return "External research unavailable; no sources gathered."
        n = output.get("sources_found", 0)
        return f"{output.get('summary') or 'Research complete.'} ({n} sources)"

    if node_name == "director_synthesis":
        pct = output.get("readiness_percent")
        summary = output.get("summary", "Assessment complete.")
        return f"Readiness {pct}%. {summary}" if pct is not None else summary

    return f"{node_name} completed."

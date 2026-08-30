"""Decisions and human approval.

The brief is explicit (S12) that an autonomous studio must not make every
production decision on its own. Consequential changes - moving scenes,
adding days, spending money, replacing a location - are proposed by the
agents and held until a human approves them.

Two properties matter here:

  - a decision carries its EVIDENCE and its IMPACT, so the human approving
    it can see why, not just what (S17 explainability)
  - a proposed decision changes nothing until approved. Approval is what
    applies it. Nothing is quietly enacted and retro-labelled.
"""

from __future__ import annotations

from persistence.active_project import current_project_id
from datetime import datetime, timezone
from typing import Optional

from api.deps import get_repo
from domain.enums import AgentRole, DecisionStatus, EventType
from domain.models import Approval, Decision
from orchestration import events
from persistence import repository as repo_mod


def _now() -> datetime:
    return datetime.now(timezone.utc)


def propose_decision(
    title: str,
    summary: str,
    evidence: str,
    impact_summary: str = "",
    cost_delta: float = 0.0,
    schedule_delta_days: int = 0,
    agents_consulted: str = "",
    requires_human_approval: bool = True,
) -> dict:
    """Proposes a consequential decision for a human to approve.

    Use this for anything that changes the plan in a way a producer would
    want to sign off: moving scenes between days, adding a shooting day,
    changing a location, or a material cost change. Do not use it for
    routine findings - those are risks or continuity issues.

    Args:
        title: what is being decided, in one line.
        summary: the recommendation, in two or three sentences.
        evidence: the facts supporting it, one per line. These must be
            things you actually established, not general reasoning.
        impact_summary: what changes if this is approved.
        cost_delta: change in projected cost. Positive means more expensive.
        schedule_delta_days: change in number of shooting days.
        agents_consulted: comma-separated agent roles that contributed.
    """
    roles: list[AgentRole] = []
    for token in agents_consulted.split(","):
        token = token.strip().lower()
        if not token:
            continue
        try:
            roles.append(AgentRole(token))
        except ValueError:
            continue

    decision = Decision(
        project_id=current_project_id(),
        title=title,
        summary=summary,
        evidence=[line.strip() for line in evidence.splitlines() if line.strip()],
        agents_consulted=roles,
        impact_summary=impact_summary,
        cost_delta=cost_delta,
        schedule_delta_days=schedule_delta_days,
        requires_human_approval=requires_human_approval,
        status=DecisionStatus.AWAITING_APPROVAL if requires_human_approval else DecisionStatus.PROPOSED,
    )
    repo = get_repo()
    repo.put(repo_mod.DECISIONS, decision)

    if requires_human_approval:
        repo.put(repo_mod.APPROVALS, Approval(project_id=current_project_id(), decision_id=decision.id))
        events.emit(
            current_project_id(),
            EventType.APPROVAL_REQUIRED,
            f"Approval required: {title}",
            actor=AgentRole.STUDIO_DIRECTOR,
            tool_name="propose_decision",
            detail={
                "decision_id": decision.id,
                "cost_delta": cost_delta,
                "schedule_delta_days": schedule_delta_days,
            },
        )

    return {
        "proposed": True,
        "decision_id": decision.id,
        "awaiting_approval": requires_human_approval,
    }


def list_decisions(only_pending: bool = False) -> list[dict]:
    """Returns decisions, optionally only those awaiting human approval."""
    rows = get_repo().list(repo_mod.DECISIONS, Decision, project_id=current_project_id())
    if only_pending:
        rows = [d for d in rows if d.status == DecisionStatus.AWAITING_APPROVAL]
    return [d.model_dump(mode="json") for d in rows]


def resolve_decision(decision_id: str, approved: bool, note: str = "") -> dict:
    """Records a human's approval or rejection. Called by the API when the
    user clicks, never by an agent - an agent approving its own proposal
    would defeat the entire point of the gate."""
    repo = get_repo()
    decision = repo.get(repo_mod.DECISIONS, decision_id, Decision)
    if decision is None:
        return {"resolved": False, "error": f"unknown decision {decision_id}"}
    if decision.status not in (DecisionStatus.AWAITING_APPROVAL, DecisionStatus.PROPOSED):
        return {"resolved": False, "error": f"decision already {decision.status.value}"}

    decision.status = DecisionStatus.APPROVED if approved else DecisionStatus.REJECTED
    repo.put(repo_mod.DECISIONS, decision)

    approvals = repo.list(repo_mod.APPROVALS, Approval, project_id=current_project_id())
    approval = next((a for a in approvals if a.decision_id == decision_id), None)
    if approval is None:
        approval = Approval(project_id=current_project_id(), decision_id=decision_id)
    approval.approved = approved
    approval.decided_at = _now()
    approval.note = note
    repo.put(repo_mod.APPROVALS, approval)

    events.emit(
        current_project_id(),
        EventType.APPROVAL_GRANTED if approved else EventType.APPROVAL_REJECTED,
        f"{'Approved' if approved else 'Rejected'}: {decision.title}",
        actor=AgentRole.STUDIO_DIRECTOR,
        detail={"decision_id": decision_id, "note": note},
    )
    return {
        "resolved": True,
        "decision_id": decision_id,
        "status": decision.status.value,
        "cost_delta": decision.cost_delta,
        "schedule_delta_days": decision.schedule_delta_days,
    }

"""The studio's agent roster, created per project.

Agent rows used to be given the id "agent_<role>" with no project in it,
which was fine while exactly one project existed. It stops being fine the
moment a second one does: the documents table is keyed by
(collection, id), so the new project's Studio Director would have
overwritten the old project's row, taking its status and task counts with
it and leaving the first film's Agents page describing the second film's
work.

Scoping the id by project fixes that, and doing it in one place means the
seeded demo and an uploaded screenplay cannot end up with different
rosters.
"""

from __future__ import annotations

from domain.enums import AgentRole, AgentStatus
from domain.models import AgentInfo
from persistence import repository as repo_mod

ROSTER: list[tuple[AgentRole, str]] = [
    (AgentRole.STUDIO_DIRECTOR, "Studio Director"),
    (AgentRole.CREATIVE, "Creative Agent"),
    (AgentRole.PRODUCTION, "Production Agent"),
    (AgentRole.RESEARCH, "Research Agent"),
    (AgentRole.CONTINUITY, "Continuity Agent"),
    (AgentRole.SCHEDULING, "Scheduling Agent"),
    (AgentRole.FINANCE, "Finance Agent"),
]


def agent_id(project_id: str, role: AgentRole) -> str:
    return f"{project_id}_agent_{role.value}"


def seed_agents(repo, project_id: str) -> None:
    """Gives a project a full roster, idempotently.

    Clears first so re-seeding cannot leave the old unscoped rows sitting
    alongside the new ones and report fourteen agents.
    """
    repo.clear_collection(repo_mod.AGENTS, project_id)
    repo.put_many(
        repo_mod.AGENTS,
        [
            AgentInfo(
                id=agent_id(project_id, role),
                project_id=project_id,
                role=role,
                display_name=name,
                status=AgentStatus.ONLINE,
            )
            for role, name in ROSTER
        ],
    )

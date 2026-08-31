"""The Prime AI domain model.

Everything the agents read and write lives here as typed Pydantic models
rather than free-form dicts. That is a deliberate product decision, not
just tidiness: the brief's core principle (S31) is that a UI claim like
"the Finance Agent recalculated the budget" must correspond to real state
actually changing. Structured, validated state is what makes that
checkable instead of a matter of trust.

Agents mutate these through tools; they never invent state in prose.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

from domain.enums import (
    AgentRole,
    AgentStatus,
    BudgetCategory,
    ConstraintKind,
    DecisionStatus,
    EventType,
    InteriorExterior,
    IssueStatus,
    MemoryKind,
    Severity,
    TaskStatus,
    TimeOfDay,
)


def _id() -> str:
    return uuid4().hex[:12]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(BaseModel):
    id: str = Field(default_factory=_id)
    created_at: datetime = Field(default_factory=_now)


# --- Creative / screenplay -------------------------------------------------


class Character(Base):
    project_id: str
    name: str
    description: str = ""
    is_principal: bool = True
    # Established facts are what the Continuity Agent checks new scenes
    # against, e.g. "has never owned a vehicle".
    established_facts: list[str] = Field(default_factory=list)


class Scene(Base):
    project_id: str
    number: int
    heading: str  # e.g. "INT. WAREHOUSE - NIGHT"
    synopsis: str = ""
    int_ext: InteriorExterior = InteriorExterior.INTERIOR
    time_of_day: TimeOfDay = TimeOfDay.DAY
    location_id: Optional[str] = None
    character_ids: list[str] = Field(default_factory=list)
    props: list[str] = Field(default_factory=list)
    page_count: float = 1.0
    # 0-100. Drives scheduling difficulty and cost, so it is a real
    # number the Production Agent sets, not a decorative bar.
    complexity: int = 20
    special_requirements: list[str] = Field(default_factory=list)
    depends_on_scene_numbers: list[int] = Field(default_factory=list)
    weather_sensitive: bool = False


class Location(Base):
    project_id: str
    name: str
    description: str = ""
    address_hint: str = ""
    is_practical: bool = True  # practical location vs. stage build
    day_rate: float = 0.0
    permit_required: bool = False
    available_from: Optional[date] = None
    available_until: Optional[date] = None
    notes: str = ""


class CastMember(Base):
    project_id: str
    character_id: str
    actor_name: str
    daily_rate: float = 0.0
    available_from: Optional[date] = None
    available_until: Optional[date] = None
    unavailable_dates: list[date] = Field(default_factory=list)


class CrewMember(Base):
    project_id: str
    name: str
    department: str
    role: str
    daily_rate: float = 0.0


# --- Production ------------------------------------------------------------


class ProductionRequirement(Base):
    project_id: str
    scene_number: Optional[int] = None
    category: str  # equipment | crew | special | transport | vfx ...
    description: str
    estimated_cost: float = 0.0
    source_agent: AgentRole = AgentRole.PRODUCTION


class ProductionConstraint(Base):
    project_id: str
    kind: ConstraintKind
    description: str
    severity: Severity = Severity.MEDIUM
    # Free-form but structured payload, e.g.
    # {"cast_member_id": "...", "blocked_dates": ["2026-09-07"]}
    detail: dict[str, Any] = Field(default_factory=dict)
    discovered_by: AgentRole = AgentRole.PRODUCTION
    active: bool = True


class ProductionRisk(Base):
    project_id: str
    title: str
    description: str
    severity: Severity = Severity.MEDIUM
    mitigation: str = ""
    raised_by: AgentRole = AgentRole.PRODUCTION
    resolved: bool = False

    # Risks belong to the analysis that raised them, and each analysis
    # re-derives them from scratch. Without this they accumulated: three
    # runs over one short film produced "Cliff Edge/Weather Safety for
    # Scene 2", "Safety for Cliff Edge Scene" and "Cliff Edge Safety" as
    # three separate rows. No two titles matched, so nothing caught it,
    # and the sidebar read 10 risks for a five-scene film.
    #
    # Superseding rather than deleting, the same way budgets and
    # schedules already version: the earlier assessment is still on
    # record, it simply is not the current one.
    run_id: Optional[str] = None
    superseded: bool = False


# --- Schedule --------------------------------------------------------------


class ScheduleDay(Base):
    project_id: str
    day_number: int
    shoot_date: Optional[date] = None
    location_id: Optional[str] = None
    scene_numbers: list[int] = Field(default_factory=list)
    cast_member_ids: list[str] = Field(default_factory=list)
    equipment: list[str] = Field(default_factory=list)
    estimated_cost: float = 0.0
    notes: str = ""


class Schedule(Base):
    """Versioned so the crisis workflow can show a real before/after
    rather than mutating history."""

    project_id: str
    version: int = 1
    days: list[ScheduleDay] = Field(default_factory=list)
    generated_by: AgentRole = AgentRole.SCHEDULING
    rationale: str = ""
    superseded: bool = False


# --- Budget ----------------------------------------------------------------


class BudgetItem(Base):
    budget_id: str
    category: BudgetCategory
    description: str
    amount: float
    scene_number: Optional[int] = None


class Budget(Base):
    project_id: str
    version: int = 1
    total_approved: float
    projected: float = 0.0
    items: list[BudgetItem] = Field(default_factory=list)
    generated_by: AgentRole = AgentRole.FINANCE
    # The brief is explicit that estimates must never be presented as
    # exact. This travels with the data so the UI cannot forget.
    is_estimate: bool = True
    notes: str = ""
    superseded: bool = False

    @property
    def contingency(self) -> float:
        return self.total_approved - self.projected

    @property
    def utilization(self) -> float:
        if self.total_approved <= 0:
            return 0.0
        return self.projected / self.total_approved


# --- Research (Parallel-backed) --------------------------------------------


class ResearchSource(BaseModel):
    """A real citation returned by the Parallel Search API. Never
    synthesised: if there is no source, there is no finding."""

    title: str
    url: str
    excerpt: str = ""


class ResearchFinding(Base):
    project_id: str
    query: str
    objective: str = ""
    summary: str
    sources: list[ResearchSource] = Field(default_factory=list)
    suitability_score: Optional[int] = None  # 0-100, when scoring a location
    pros: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    related_location_id: Optional[str] = None


# --- Continuity ------------------------------------------------------------


class ContinuityIssue(Base):
    project_id: str
    scene_number: Optional[int] = None
    character_id: Optional[str] = None
    title: str
    established: str  # what the project already established
    conflict: str  # what contradicts it
    severity: Severity = Severity.MEDIUM
    recommendation: str = ""
    status: IssueStatus = IssueStatus.OPEN


# --- Governance: decisions and approvals -----------------------------------


class Decision(Base):
    """Explainability is a first-class requirement (S17): every consequential
    decision carries its evidence, which agents contributed, and its
    impact, so the UI can show reasoning without exposing raw
    chain-of-thought."""

    project_id: str
    title: str
    summary: str
    evidence: list[str] = Field(default_factory=list)
    agents_consulted: list[AgentRole] = Field(default_factory=list)
    impact_summary: str = ""
    cost_delta: float = 0.0
    schedule_delta_days: int = 0
    status: DecisionStatus = DecisionStatus.PROPOSED
    requires_human_approval: bool = True


class Approval(Base):
    project_id: str
    decision_id: str
    approved: Optional[bool] = None
    decided_at: Optional[datetime] = None
    note: str = ""


# --- Agents, tasks, events, memory -----------------------------------------


class AgentInfo(Base):
    """Operational state for an agent. Deliberately no fabricated
    'intelligence score' (S29) - only things that are really true."""

    project_id: str
    role: AgentRole
    display_name: str
    status: AgentStatus = AgentStatus.ONLINE
    current_task_id: Optional[str] = None
    tasks_completed: int = 0
    tasks_failed: int = 0
    last_action: str = ""
    last_action_at: Optional[datetime] = None


class AgentTask(Base):
    project_id: str
    objective_id: Optional[str] = None
    assigned_to: AgentRole
    title: str
    detail: str = ""
    status: TaskStatus = TaskStatus.PENDING
    depends_on_task_ids: list[str] = Field(default_factory=list)
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    error: str = ""
    result_summary: str = ""


class AgentEvent(Base):
    """The append-only stream powering both the live Agent Activity panel
    and the Activity timeline."""

    project_id: str
    type: EventType
    actor: Optional[AgentRole] = None
    message: str
    task_id: Optional[str] = None
    tool_name: Optional[str] = None
    duration_ms: Optional[int] = None
    detail: dict[str, Any] = Field(default_factory=dict)


class MemoryItem(Base):
    """Shared project memory. Agents retrieve relevant slices rather than
    being handed the whole project blindly every call (S13)."""

    project_id: str
    kind: MemoryKind
    key: str
    content: str
    source_agent: Optional[AgentRole] = None
    tags: list[str] = Field(default_factory=list)


# --- Objective + project ---------------------------------------------------


class Objective(Base):
    """A user instruction to the Studio Director, e.g. 'Prepare Project
    Aurora for production'."""

    project_id: str
    text: str
    plan_summary: str = ""
    status: TaskStatus = TaskStatus.PENDING
    finished_at: Optional[datetime] = None


class AnalysisRun(Base):
    """One end-to-end pass of the studio over the project.

    Kept separate from Objective so the user gets a browsable history:
    what was analysed, against which script, how it ended, and what the
    Director concluded. A run that timed out or was cancelled is recorded
    as such rather than quietly vanishing.
    """

    project_id: str
    objective_text: str
    source_label: str = "Project Aurora (demo)"
    status: TaskStatus = TaskStatus.RUNNING
    started_at: datetime = Field(default_factory=_now)
    finished_at: Optional[datetime] = None
    duration_ms: Optional[int] = None
    readiness_percent: Optional[int] = None
    summary: str = ""
    blocking_issues: list[str] = Field(default_factory=list)
    agents_run: list[str] = Field(default_factory=list)
    error: str = ""


class Project(Base):
    # Which anonymous workspace uploaded this. The bundled demo is owned
    # by the shared workspace and visible to everyone; a screenplay
    # someone uploads is listed only for them, so several people can use
    # the hosted demo at once without seeing each other's films.
    owner_id: str = "shared"
    name: str
    codename: str = ""
    genre: str = ""
    logline: str = ""
    synopsis: str = ""
    screenplay_text: str = ""
    total_budget: float = 0.0
    target_shoot_days: int = 0
    principal_photography_start: Optional[date] = None

    # --- provenance ---------------------------------------------------
    # Which film's data is actually loaded. Without this, uploading a
    # screenplay left Aurora's cast, budget, locations and constraints in
    # place, so specialists analysed a real script against a different
    # film's production data. The Studio Director caught the mismatch on
    # its own and flagged it as the top blocking issue, which is the right
    # failure mode but the wrong situation to be in.
    is_demo: bool = True
    screenplay_source_name: str = ""
    # True once an uploaded screenplay has been broken down into scenes
    # and characters, so ingestion runs once rather than on every run.
    screenplay_ingested: bool = False

    @property
    def has_production_data(self) -> bool:
        """Whether cast, budget and location data exist for this film.
        An uploaded screenplay has none until the user supplies it, and
        the UI and agents must say so rather than borrowing the demo's."""
        return self.is_demo

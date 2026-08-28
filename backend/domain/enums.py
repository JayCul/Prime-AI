"""Enumerations for the Prime AI domain model.

Kept in one place so agents, persistence, and the API all speak the same
vocabulary. Every value here is something an agent may need to read or
write, so they are plain strings (str, Enum) to stay JSON-friendly across
the tool boundary.
"""

from __future__ import annotations

from enum import Enum


class AgentRole(str, Enum):
    STUDIO_DIRECTOR = "studio_director"
    CREATIVE = "creative"
    PRODUCTION = "production"
    RESEARCH = "research"
    CONTINUITY = "continuity"
    SCHEDULING = "scheduling"
    FINANCE = "finance"


class AgentStatus(str, Enum):
    """Operational status only. The brief explicitly warns against
    fabricated intelligence scores, so there is deliberately no
    'confidence' or 'IQ' style field here."""

    ONLINE = "online"
    WORKING = "working"
    WAITING = "waiting"
    BLOCKED = "blocked"
    FAILED = "failed"


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class EventType(str, Enum):
    """The event vocabulary from the brief (S14). Everything the Activity
    timeline and the live Agent panel render comes from these."""

    PROJECT_CREATED = "PROJECT_CREATED"
    OBJECTIVE_RECEIVED = "OBJECTIVE_RECEIVED"
    PLAN_CREATED = "PLAN_CREATED"
    TASK_ASSIGNED = "TASK_ASSIGNED"
    TASK_STARTED = "TASK_STARTED"
    TASK_COMPLETED = "TASK_COMPLETED"
    TASK_FAILED = "TASK_FAILED"
    SCREENPLAY_ANALYZED = "SCREENPLAY_ANALYZED"
    PRODUCTION_REQUIREMENTS_READY = "PRODUCTION_REQUIREMENTS_READY"
    RESEARCH_REQUESTED = "RESEARCH_REQUESTED"
    RESEARCH_COMPLETED = "RESEARCH_COMPLETED"
    CONTINUITY_ALERT_CREATED = "CONTINUITY_ALERT_CREATED"
    SCHEDULE_GENERATED = "SCHEDULE_GENERATED"
    BUDGET_UPDATED = "BUDGET_UPDATED"
    MEMORY_UPDATED = "MEMORY_UPDATED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    APPROVAL_GRANTED = "APPROVAL_GRANTED"
    APPROVAL_REJECTED = "APPROVAL_REJECTED"
    PRODUCTION_DISRUPTION = "PRODUCTION_DISRUPTION"
    SCHEDULE_REPLAN_REQUESTED = "SCHEDULE_REPLAN_REQUESTED"
    OBJECTIVE_COMPLETED = "OBJECTIVE_COMPLETED"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class TimeOfDay(str, Enum):
    DAY = "day"
    NIGHT = "night"
    DAWN = "dawn"
    DUSK = "dusk"


class InteriorExterior(str, Enum):
    INTERIOR = "INT"
    EXTERIOR = "EXT"
    BOTH = "INT/EXT"


class IssueStatus(str, Enum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class DecisionStatus(str, Enum):
    PROPOSED = "proposed"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    REVISION_REQUESTED = "revision_requested"


class ConstraintKind(str, Enum):
    ACTOR_AVAILABILITY = "actor_availability"
    LOCATION_AVAILABILITY = "location_availability"
    WEATHER = "weather"
    BUDGET = "budget"
    EQUIPMENT = "equipment"
    PERMIT = "permit"
    OTHER = "other"


class BudgetCategory(str, Enum):
    CAST = "cast"
    CREW = "crew"
    LOCATIONS = "locations"
    EQUIPMENT = "equipment"
    VFX = "vfx"
    TRANSPORT = "transport"
    PERMITS = "permits"
    CONTINGENCY = "contingency"
    OTHER = "other"


class MemoryKind(str, Enum):
    SCREENPLAY_FACT = "screenplay_fact"
    CHARACTER_FACT = "character_fact"
    PRODUCTION_CONSTRAINT = "production_constraint"
    RESEARCH_FINDING = "research_finding"
    DECISION = "decision"
    AGENT_OUTPUT = "agent_output"

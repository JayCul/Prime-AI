"""Project Aurora: the demo film.

EVERYTHING IN THIS FILE IS FICTION. The film, its cast, their day rates,
the locations and the budget are invented to give the agents a realistic
project to operate on. Nothing here is derived from a real production,
and none of it comes from an uploaded screenplay.

That matters for reading the UI honestly:

  - Budget "version 1" ($452,700 projected against $480,000 approved) is
    this file's hardcoded numbers. The contingency and utilisation shown
    next to it are computed from them, but the inputs are made up.
  - Budget version 2+ IS real: the Finance Agent derives it from the cast
    and location day rates below multiplied by the days the Scheduling
    Agent actually assigned, and Python sums the line items.
  - An UPLOADED screenplay gets no budget at all, because it carries no
    rate card. See api/script_upload.py, which clears all of this.

The day rates are chosen to be plausible for a medium-budget feature,
not researched. Treat them as set dressing.

Five deliberate problems are planted here, because the crisis workflow
later has to find real things rather than invent them:

  1. Continuity contradiction - Marcus is established as never having
     owned a vehicle, then scene 37 has him arriving by car.
  2. Actor availability - Nadia Okonkwo (lead) is unavailable Sept 7,
     which is shoot Day 7.
  3. Location availability - the Waterfront is released to another
     production from Sept 7, colliding with the same day.
  4. Weather sensitivity - scene 32 is a night exterior on the waterfront.
  5. Budget risk - night shoots and VFX push the projection close to the
     ceiling, so any added day matters.

Those first four all converge on Day 7, which is what makes the
crisis demo a genuine multi-agent problem instead of a single lookup.
"""

from __future__ import annotations

from datetime import date

import config
from domain.enums import (
    AgentRole,
    AgentStatus,
    BudgetCategory,
    ConstraintKind,
    InteriorExterior,
    IssueStatus,
    MemoryKind,
    Severity,
    TimeOfDay,
)
from domain.models import (
    AgentInfo,
    Budget,
    BudgetItem,
    CastMember,
    Character,
    ContinuityIssue,
    CrewMember,
    Location,
    MemoryItem,
    ProductionConstraint,
    ProductionRisk,
    Project,
    Scene,
)
from persistence import repository as repo_mod
from persistence.repository import Repository

PROJECT_ID = config.PROJECT_ID
SHOOT_START = date(2026, 9, 1)


def _character_rows(pid: str) -> list[Character]:
    return [
        Character(
            id="ch_marcus",
            project_id=pid,
            name="Marcus Reyes",
            description="Former orbital systems engineer, now a dock worker hiding from his past.",
            established_facts=[
                "Has never owned a vehicle; travels by tram or on foot.",
                "Left the Aurora program after the 2031 incident.",
                "Brother to Elena; they have not spoken in six years.",
            ],
        ),
        Character(
            id="ch_elena",
            project_id=pid,
            name="Elena Reyes",
            description="Investigative journalist chasing the Aurora cover-up.",
            established_facts=[
                "Estranged sister of Marcus.",
                "Carries her late mother's film camera in every scene.",
            ],
        ),
        Character(
            id="ch_kade",
            project_id=pid,
            name="Dr. Ivo Kade",
            description="Director of the Aurora Laboratory. Believes the cover-up was mercy.",
            established_facts=["Walks with a cane after the incident."],
        ),
        Character(
            id="ch_sana",
            project_id=pid,
            name="Sana Whitfield",
            description="Corporate fixer sent to close the Aurora file permanently.",
            established_facts=["Never appears without her earpiece."],
        ),
        Character(
            id="ch_tobi",
            project_id=pid,
            name="Tobi Adeyemi",
            description="Dock foreman; Marcus's only friend and reluctant accomplice.",
            established_facts=["Owns the only working truck on the waterfront."],
            is_principal=False,
        ),
    ]


def _location_rows(pid: str) -> list[Location]:
    return [
        Location(
            id="loc_warehouse",
            project_id=pid,
            name="Dockside Warehouse",
            description="Cavernous freight warehouse; practical for night interiors.",
            day_rate=4200.0,
            permit_required=False,
            notes="Power available. Doubles for two different story locations.",
        ),
        Location(
            id="loc_apartment",
            project_id=pid,
            name="Marcus's Apartment",
            description="Cramped third-floor walk-up above a laundromat.",
            day_rate=1800.0,
            notes="Tight for crew; limited to a 12-person unit.",
        ),
        Location(
            id="loc_waterfront",
            project_id=pid,
            name="Lagos Waterfront",
            description="Working waterfront with container cranes; the film's signature exterior.",
            day_rate=6500.0,
            permit_required=True,
            # Planted problem 3: released to another production from Sept 7.
            available_from=date(2026, 9, 1),
            available_until=date(2026, 9, 6),
            notes="Held only through Sept 6; another production takes the berth after.",
        ),
        Location(
            id="loc_laboratory",
            project_id=pid,
            name="Aurora Laboratory",
            description="Decommissioned research floor; clean-room aesthetic.",
            day_rate=5100.0,
            permit_required=True,
            notes="VFX-heavy. Requires set dressing days.",
        ),
        Location(
            id="loc_street",
            project_id=pid,
            name="Old Town Street",
            description="Two-block period-neutral street for pursuit sequences.",
            day_rate=3900.0,
            permit_required=True,
            notes="Traffic management required; night work restricted after 01:00.",
        ),
    ]


def _cast_rows(pid: str) -> list[CastMember]:
    return [
        CastMember(
            id="cast_marcus",
            project_id=pid,
            character_id="ch_marcus",
            actor_name="Nadia Okonkwo",
            daily_rate=9500.0,
            available_from=date(2026, 9, 1),
            available_until=date(2026, 9, 30),
            # Planted problem 2: the lead is out on Sept 7 = shoot Day 7.
            unavailable_dates=[date(2026, 9, 7)],
        ),
        CastMember(
            id="cast_elena",
            project_id=pid,
            character_id="ch_elena",
            actor_name="Priya Raman",
            daily_rate=7800.0,
            available_from=date(2026, 9, 1),
            available_until=date(2026, 9, 30),
        ),
        CastMember(
            id="cast_kade",
            project_id=pid,
            character_id="ch_kade",
            actor_name="Ruben Alvarez",
            daily_rate=6400.0,
        ),
        CastMember(
            id="cast_sana",
            project_id=pid,
            character_id="ch_sana",
            actor_name="Mei Lin Chow",
            daily_rate=6900.0,
        ),
        CastMember(
            id="cast_tobi",
            project_id=pid,
            character_id="ch_tobi",
            actor_name="Kwame Boateng",
            daily_rate=3200.0,
        ),
    ]


# Hand-authored beats for the scenes the demo actually touches. The rest
# are generated around these so the screenplay reads as a real 47-scene
# film rather than 47 clones.
_KEY_SCENES: dict[int, dict] = {
    9: {
        "heading": "INT. MARCUS'S APARTMENT - NIGHT",
        "synopsis": "Marcus refuses Elena's request for help. He tells her he has nothing left, not even a way out of the city.",
        "loc": "loc_apartment",
        "chars": ["ch_marcus", "ch_elena"],
        "tod": TimeOfDay.NIGHT,
        "ie": InteriorExterior.INTERIOR,
        "props": ["film camera", "eviction notice"],
        "complexity": 30,
    },
    14: {
        "heading": "INT. DOCKSIDE WAREHOUSE - NIGHT",
        "synopsis": "Marcus and Elena search the freight manifests. Rain hammers the roof; a vehicle idles outside.",
        "loc": "loc_warehouse",
        "chars": ["ch_marcus", "ch_elena"],
        "tod": TimeOfDay.NIGHT,
        "ie": InteriorExterior.INTERIOR,
        "props": ["briefcase", "phone", "manifest binder"],
        "complexity": 80,
        "special": ["Night shoot", "Rain effect", "Vehicle", "3 crew departments"],
        "deps": [9],
    },
    22: {
        "heading": "INT. AURORA LABORATORY - DAY",
        "synopsis": "Kade shows Elena the sealed archive and explains why the truth was buried.",
        "loc": "loc_laboratory",
        "chars": ["ch_elena", "ch_kade"],
        "tod": TimeOfDay.DAY,
        "ie": InteriorExterior.INTERIOR,
        "props": ["archive drive", "cane"],
        "complexity": 65,
        "special": ["VFX plate", "Set dressing"],
        "deps": [14],
    },
    31: {
        "heading": "EXT. OLD TOWN STREET - NIGHT",
        "synopsis": "Sana's team closes in. Marcus and Elena split up in the crowd.",
        "loc": "loc_street",
        "chars": ["ch_marcus", "ch_elena", "ch_sana"],
        "tod": TimeOfDay.NIGHT,
        "ie": InteriorExterior.EXTERIOR,
        "props": ["earpiece"],
        "complexity": 85,
        "special": ["Night shoot", "Traffic management", "Stunt coordination"],
        "deps": [22],
    },
    32: {
        "heading": "EXT. LAGOS WATERFRONT - NIGHT",
        "synopsis": "The handoff on the pier. Cranes loom; the water is black and moving.",
        "loc": "loc_waterfront",
        "chars": ["ch_marcus", "ch_sana", "ch_tobi"],
        "tod": TimeOfDay.NIGHT,
        "ie": InteriorExterior.EXTERIOR,
        "props": ["briefcase", "truck keys"],
        "complexity": 92,
        "special": ["Night shoot", "Water safety unit", "Crane lighting"],
        "deps": [31],
        # Planted problem 4.
        "weather": True,
    },
    37: {
        "heading": "INT. DOCKSIDE WAREHOUSE - NIGHT",
        "synopsis": "Marcus arrives at the meeting and claims he drove himself there.",
        "loc": "loc_warehouse",
        "chars": ["ch_marcus", "ch_tobi"],
        "tod": TimeOfDay.NIGHT,
        "ie": InteriorExterior.INTERIOR,
        "props": ["truck keys"],
        "complexity": 45,
        "deps": [32],
    },
}

_FILLER = [
    ("INT. DOCKSIDE WAREHOUSE - DAY", "loc_warehouse", InteriorExterior.INTERIOR, TimeOfDay.DAY),
    ("INT. MARCUS'S APARTMENT - DAY", "loc_apartment", InteriorExterior.INTERIOR, TimeOfDay.DAY),
    ("EXT. LAGOS WATERFRONT - DAY", "loc_waterfront", InteriorExterior.EXTERIOR, TimeOfDay.DAY),
    ("INT. AURORA LABORATORY - NIGHT", "loc_laboratory", InteriorExterior.INTERIOR, TimeOfDay.NIGHT),
    ("EXT. OLD TOWN STREET - DAY", "loc_street", InteriorExterior.EXTERIOR, TimeOfDay.DAY),
]

_FILLER_SYNOPSES = [
    "Marcus works the freight line, avoiding questions.",
    "Elena reviews her notes and calls a source who does not pick up.",
    "Tobi warns Marcus that people have been asking after him.",
    "Sana reviews surveillance and marks a name.",
    "Kade rehearses a statement he will never give.",
    "Elena photographs a manifest she should not have.",
    "Marcus watches the tram pull away without boarding it.",
]


def _scene_rows(pid: str) -> list[Scene]:
    scenes: list[Scene] = []
    for number in range(1, 48):
        if number in _KEY_SCENES:
            k = _KEY_SCENES[number]
            scenes.append(
                Scene(
                    id=f"sc_{number:02d}",
                    project_id=pid,
                    number=number,
                    heading=k["heading"],
                    synopsis=k["synopsis"],
                    int_ext=k["ie"],
                    time_of_day=k["tod"],
                    location_id=k["loc"],
                    character_ids=k["chars"],
                    props=k.get("props", []),
                    page_count=round(1.0 + (number % 4) * 0.6, 1),
                    complexity=k["complexity"],
                    special_requirements=k.get("special", []),
                    depends_on_scene_numbers=k.get("deps", []),
                    weather_sensitive=k.get("weather", False),
                )
            )
            continue

        heading, loc, ie, tod = _FILLER[number % len(_FILLER)]
        cast_pool = ["ch_marcus", "ch_elena", "ch_kade", "ch_sana", "ch_tobi"]
        chars = [cast_pool[number % 5]]
        if number % 3 == 0:
            chars.append(cast_pool[(number + 2) % 5])
        scenes.append(
            Scene(
                id=f"sc_{number:02d}",
                project_id=pid,
                number=number,
                heading=heading,
                synopsis=_FILLER_SYNOPSES[number % len(_FILLER_SYNOPSES)],
                int_ext=ie,
                time_of_day=tod,
                location_id=loc,
                character_ids=chars,
                props=[],
                page_count=round(0.8 + (number % 5) * 0.4, 1),
                complexity=15 + (number * 7) % 45,
                weather_sensitive=(ie == InteriorExterior.EXTERIOR and number % 9 == 0),
            )
        )
    return scenes


def _budget_rows(pid: str) -> Budget:
    budget = Budget(
        id="bud_v1",
        project_id=pid,
        version=1,
        total_approved=480_000.0,
        projected=452_700.0,
        notes="Initial projection from breakdown. Estimate, not a quote.",
    )
    items = [
        ("Principal cast (24 days)", BudgetCategory.CAST, 168_400.0),
        ("Crew (24 days, 38 head)", BudgetCategory.CREW, 121_000.0),
        ("Location fees and holds", BudgetCategory.LOCATIONS, 58_300.0),
        ("Camera, grip and lighting", BudgetCategory.EQUIPMENT, 42_500.0),
        ("VFX (Aurora laboratory plates)", BudgetCategory.VFX, 31_000.0),
        ("Transport and logistics", BudgetCategory.TRANSPORT, 18_600.0),
        ("Permits (waterfront, street)", BudgetCategory.PERMITS, 12_900.0),
    ]
    budget.items = [
        BudgetItem(budget_id=budget.id, category=cat, description=desc, amount=amt)
        for desc, cat, amt in items
    ]
    return budget


def seed(repo: Repository, *, force: bool = False) -> Project:
    """Idempotent by default; `force=True` wipes and reseeds (Demo reset)."""
    existing = repo.get(repo_mod.PROJECTS, PROJECT_ID, Project)
    if existing and not force:
        return existing
    if force:
        repo.clear_project(PROJECT_ID)

    project = Project(
        id=PROJECT_ID,
        name="Aurora",
        codename="PROJECT AURORA",
        genre="Sci-fi thriller",
        logline=(
            "A disgraced orbital engineer and his estranged sister race to expose "
            "the cover-up that killed the Aurora program before a corporate fixer "
            "closes the file for good."
        ),
        synopsis=(
            "Medium-budget sci-fi thriller shot practically across five locations, "
            "with a night-heavy schedule and a single VFX-driven laboratory sequence."
        ),
        total_budget=480_000.0,
        target_shoot_days=24,
        principal_photography_start=SHOOT_START,
    )
    repo.put(repo_mod.PROJECTS, project)

    repo.put_many(repo_mod.CHARACTERS, _character_rows(PROJECT_ID))
    repo.put_many(repo_mod.LOCATIONS, _location_rows(PROJECT_ID))
    repo.put_many(repo_mod.CAST, _cast_rows(PROJECT_ID))
    repo.put_many(repo_mod.SCENES, _scene_rows(PROJECT_ID))
    repo.put(repo_mod.BUDGETS, _budget_rows(PROJECT_ID))

    repo.put_many(
        repo_mod.CREW,
        [
            CrewMember(project_id=PROJECT_ID, name="Ada Nwosu", department="Camera", role="DP", daily_rate=1400.0),
            CrewMember(project_id=PROJECT_ID, name="Jonas Bakke", department="Grip", role="Key Grip", daily_rate=850.0),
            CrewMember(project_id=PROJECT_ID, name="Lucia Ferrer", department="Art", role="Production Designer", daily_rate=1100.0),
            CrewMember(project_id=PROJECT_ID, name="Sam Otieno", department="Sound", role="Mixer", daily_rate=900.0),
        ],
    )

    # Planted problems 2 and 3, as first-class constraints the agents read.
    repo.put_many(
        repo_mod.CONSTRAINTS,
        [
            ProductionConstraint(
                id="con_actor_day7",
                project_id=PROJECT_ID,
                kind=ConstraintKind.ACTOR_AVAILABILITY,
                description="Nadia Okonkwo (Marcus) is unavailable on 2026-09-07.",
                severity=Severity.HIGH,
                detail={"cast_member_id": "cast_marcus", "blocked_dates": ["2026-09-07"]},
            ),
            ProductionConstraint(
                id="con_waterfront_hold",
                project_id=PROJECT_ID,
                kind=ConstraintKind.LOCATION_AVAILABILITY,
                description="Lagos Waterfront is only held through 2026-09-06.",
                severity=Severity.HIGH,
                detail={"location_id": "loc_waterfront", "available_until": "2026-09-06"},
            ),
            ProductionConstraint(
                id="con_street_curfew",
                project_id=PROJECT_ID,
                kind=ConstraintKind.PERMIT,
                description="Old Town Street night work must wrap by 01:00.",
                severity=Severity.MEDIUM,
                detail={"location_id": "loc_street", "curfew": "01:00"},
            ),
        ],
    )

    # Planted problem 1: a real contradiction for the Continuity Agent.
    repo.put(
        repo_mod.CONTINUITY,
        ContinuityIssue(
            id="cont_marcus_vehicle",
            project_id=PROJECT_ID,
            scene_number=37,
            character_id="ch_marcus",
            title="Marcus arrives by car despite never owning a vehicle",
            established="Marcus has never owned a vehicle; he travels by tram or on foot (scenes 9, 21).",
            conflict="Scene 37 has Marcus state he drove himself to the warehouse.",
            severity=Severity.HIGH,
            recommendation=(
                "Resolve before production: either have Marcus borrow Tobi's truck on screen "
                "in scene 32, or revise the scene 37 line."
            ),
            status=IssueStatus.OPEN,
        ),
    )

    # Planted problem 5.
    repo.put_many(
        repo_mod.RISKS,
        [
            ProductionRisk(
                id="risk_night_budget",
                project_id=PROJECT_ID,
                title="Night shoots consume most of the contingency",
                description=(
                    "11 of 24 scheduled days are night work. Overtime exposure means any "
                    "added production day moves the projection close to the ceiling."
                ),
                severity=Severity.HIGH,
                mitigation="Group night exteriors; avoid adding days without offsetting savings.",
                raised_by=AgentRole.FINANCE,
            ),
            ProductionRisk(
                id="risk_waterfront_weather",
                project_id=PROJECT_ID,
                title="Scene 32 is a weather-exposed night exterior",
                description="Waterfront night work has no cover set and no weather day allocated.",
                severity=Severity.MEDIUM,
                mitigation="Identify a cover set before the waterfront block.",
                raised_by=AgentRole.PRODUCTION,
            ),
        ],
    )

    # Seed memory with the facts the Continuity Agent must reason against.
    repo.put_many(
        repo_mod.MEMORY,
        [
            MemoryItem(
                project_id=PROJECT_ID,
                kind=MemoryKind.CHARACTER_FACT,
                key="marcus.no_vehicle",
                content="Marcus has never owned a vehicle; established in scenes 9 and 21.",
                source_agent=AgentRole.CREATIVE,
                tags=["marcus", "continuity", "vehicle"],
            ),
            MemoryItem(
                project_id=PROJECT_ID,
                kind=MemoryKind.PRODUCTION_CONSTRAINT,
                key="waterfront.hold_until",
                content="Lagos Waterfront is held only through 2026-09-06.",
                source_agent=AgentRole.PRODUCTION,
                tags=["waterfront", "location", "availability"],
            ),
        ],
    )

    repo.put_many(
        repo_mod.AGENTS,
        [
            AgentInfo(
                id=f"agent_{role.value}",
                project_id=PROJECT_ID,
                role=role,
                display_name=name,
                status=AgentStatus.ONLINE,
            )
            for role, name in [
                (AgentRole.STUDIO_DIRECTOR, "Studio Director"),
                (AgentRole.CREATIVE, "Creative Agent"),
                (AgentRole.PRODUCTION, "Production Agent"),
                (AgentRole.RESEARCH, "Research Agent"),
                (AgentRole.CONTINUITY, "Continuity Agent"),
                (AgentRole.SCHEDULING, "Scheduling Agent"),
                (AgentRole.FINANCE, "Finance Agent"),
            ]
        ],
    )

    return project

# Prime AI

**The Autonomous Operating System for Film Production**

*From screenplay to shooting schedule, powered by a team of AI agents.*

Prime AI is a virtual film studio run by cooperating AI agents. A Studio
Director interprets a production objective, delegates to specialists, and
they collectively operate real project state: screenplay breakdown,
production requirements, external research, scheduling, budget and
continuity, with human approval on consequential decisions.

Built for the Agentic Cinema hackathon, **Parallel track**.

## The agents

| Agent | Does |
|---|---|
| **Studio Director** | Interprets the objective, delegates, synthesises, proposes decisions |
| **Script Ingest** | Breaks an uploaded screenplay into scenes, characters and locations |
| **Creative** | Themes, props, story dependencies, ambiguities needing a human |
| **Production** | Locations, crew, equipment, complexity, production risks |
| **Research** | External web research with real citations, via Parallel Search |
| **Scheduling** | Builds and validates the shooting schedule against constraints |
| **Finance** | Costs the production, flags budget risk |
| **Continuity** | Finds contradictions against established facts |

## How it works

```
START -> director_planner
              |
              v
        script_ingest
              |
  +-----------+-----------+
  v           v           v
creative  production  research      (concurrent)
  |           |           |
  +-----------+-----------+
              v
       analysis_done  (JoinNode)
              v
         scheduling
              v
          finance
              v
      director_synthesis
```

Orchestration uses ADK's graph `Workflow` engine. Three things are
load-bearing rather than stylistic, and each was learned by running it:

1. **The JoinNode.** Wiring several nodes straight into one successor
   makes that successor run once *per inbound edge* - measured, it ran
   twice. That would double Gemini Pro calls and could produce two
   conflicting assessments for one objective.
2. **Scheduling and Finance are sequential.** Finance costs the schedule,
   so it cannot run alongside the agent producing it.
3. **Per-node timeouts.** A whole-run ceiling alone is the wrong
   instrument: when one agent hung it burned 364 of 420 seconds and every
   downstream stage was lost. Bounding each node turns that into a
   degraded result instead of no result.

## The honesty principle

If the UI says an agent found something, that finding is in the database.
Agents mutate state only through tools; read endpoints return persisted
state and nothing else.

This is enforced in several concrete places:

- research **refuses** to save a finding with no real source URL, and
  reports "I could not check" rather than answering from memory when
  Parallel is unconfigured
- budget totals are summed in Python from the agent's line items, never
  taken from a stated total
- an uploaded screenplay gets **no** invented day rates; Finance is told
  a zero rate card means it lacks the data and must say so
- a proposed decision changes nothing until a human approves it, and
  `resolve_decision` is reachable only from the UI

## The crisis demo

1. Run an analysis so a real schedule exists
2. **Simulate production crisis** - injects real constraints (lead actor
   unavailable, location released early, severe weather) converging on a
   day the schedule actually uses
3. **Run agent recovery** - Scheduling re-plans, Continuity checks the
   moves, Finance re-costs, the Director compares options
4. **Approve or reject** the proposed decision on the Decisions page

Nothing here is animated. The constraints are the same ones the agents
already read, so the recovery is the agents genuinely solving a problem.

## Running it

Backend:

```bash
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
cp .env.example .env          # then set PARALLEL_API_KEY
gcloud auth application-default login
.venv/Scripts/python.exe -m uvicorn app:app --port 8100
```

Frontend:

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open http://localhost:5173.

## Tests

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
npm --prefix frontend run typecheck
```

Note: `tsc --noEmit` against Vite's `tsconfig.json` is a silent no-op
(it only holds project references). The `typecheck` script uses `tsc -b`,
which actually checks.

## Stack

- **Gemini 2.5 Pro / Flash** on Vertex AI, via `google-adk`
- **Parallel Search API** (`parallel-web`) for research with real citations
- FastAPI + SSE, React 19 + TypeScript + Vite, SQLite
- MIT licensed

See `docs/decisions.md` for the full decision log.

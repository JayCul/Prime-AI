# Prime AI

**The Autonomous Operating System for Film Production**

*From screenplay to shooting schedule, powered by a team of AI agents.*

Prime AI is a virtual film studio run by cooperating AI agents. A Studio
Director interprets a production objective, delegates to specialists, and
they collectively operate real project state: screenplay analysis,
production requirements, research, scheduling, budget and continuity.

Built for the Agentic Cinema hackathon, **Parallel track**.

## How it works

```
START -> Studio Director (plans, delegates)
              |
      +-------+-------+
      v               v
  Creative        Production      (concurrent)
      |               |
      +-------+-------+
              v
        JoinNode (waits for all)
              v
  Studio Director (synthesises readiness)
```

Orchestration uses ADK's graph `Workflow` engine. The `JoinNode` is
load-bearing, not decorative: without it, synthesis runs once per inbound
edge. See `docs/decisions.md`.

## The honesty principle

If the UI says an agent found something, that finding is in the database.
Agents mutate state only through tools; read endpoints return persisted
state and nothing else. Specialists not yet wired into the graph are
shown as "planned", never as working.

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

Then open http://localhost:5173 and press **Prepare for production**.

## Tests

```bash
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q
```

## Stack

- **Gemini 2.5 Pro / Flash** on Vertex AI, via `google-adk`
- **Parallel Search API** (`parallel-web`) for research with real citations
- FastAPI + SSE, React 19 + TypeScript + Vite
- MIT licensed

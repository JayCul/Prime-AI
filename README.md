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
              v
      persist_breakdown          (writes scenes/characters/locations)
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

Orchestration uses ADK's graph `Workflow` engine. Four things are
load-bearing rather than stylistic, and each was learned by running it:

1. **persist_breakdown is a node.** An `LlmAgent` returns its result
   through session state, not as a node output event, so the runner could
   only see the screenplay breakdown once the whole graph had finished and
   wrote it then. Measured on a real upload: scheduling ran at 07:17:28,
   finance at 07:17:36, the Director synthesised at 07:17:55, and the
   scenes were not written until 07:18:06. All three queried an empty
   database and truthfully reported having no scenes, so an uploaded
   screenplay could never produce a schedule. Making the write a node puts
   it where the data dependency actually is.
2. **The JoinNode.** Wiring several nodes straight into one successor
   makes that successor run once *per inbound edge* - measured, it ran
   twice. That would double Gemini Pro calls and could produce two
   conflicting assessments for one objective.
3. **Scheduling and Finance are sequential.** Finance costs the schedule,
   so it cannot run alongside the agent producing it.
4. **Per-agent budgets, enforced from inside the agent.** A whole-run
   ceiling alone is the wrong instrument: when one agent hung it burned
   364 of 420 seconds and every downstream stage was lost. But ADK's own
   `node(timeout=...)` is also wrong here, because it raises
   `NodeTimeoutError`, which propagates out of `Runner.run_async` and
   aborts the entire graph. Finance timing out took the whole objective
   with it, in one run out of three. `bounded()` drives each agent under
   its own deadline, so a timeout ends that node early with whatever it
   produced and the graph continues to synthesis. Verified live with a
   forced 3s Finance budget: the run completes, the Director synthesises
   from the other specialists, and the report leads with *"Finance ran
   out of time and did not report. This assessment is based on partial
   analysis."*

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
- when prompting fails anyway, the runner **catches it**: after every run
  it compares what the agents claimed against what they stored, and posts
  a visible warning on divergence. It fires in practice, e.g. *"Finance
  reported $41,800 but the saved budget is $39,600. The figure was not
  persisted, so the saved budget is authoritative."*
- the Studio Director is given tools that can observe what it is asked to
  verify. It once reported "we have no schedule, locations, or cast" with
  a three-day schedule in the database, because nothing in its toolset
  could see one

## Projects

Every screenplay you upload becomes its own project, switchable from the
name in the header. This was not true originally: a single project row was
overwritten on each upload and the previous film's scenes, characters,
budget and schedule were deleted to make room, so analysing a second
screenplay destroyed the first.

The bundled demo (Project Aurora) is a project like any other and survives
uploads. `POST /api/crisis/reset-demo` restores it without touching films
you have uploaded.

## Try it

`samples/the-drowned-bell.txt` is an original screenplay written for
testing, so anyone can exercise the whole pipeline without supplying
their own script. Upload it on **New analysis**.

It is built to give the agents real material: seven scenes across three
locations, a night exterior on water, an underwater sequence, and a
practical rain effect. Measured on a real run: 7 scenes, 3 characters, a
3-day schedule that groups both reservoir days together and leaves the
caravan interior for its own day, and three risks including "electrical
hazards near water at night".

It also contains a deliberate continuity error. Nora is established as
not having driven since an accident, and the final scene has her drive a
truck. The Continuity Agent runs during crisis recovery rather than the
first analysis, so to see it caught: run the analysis, then
**Simulate production crisis**, then **Run agent recovery**.

## Several people at once

The hosted demo is one deployment that more than one person opens. Each
browser generates an anonymous workspace id, kept in localStorage and
sent as a header, so uploads are private to whoever made them and the
project switcher lists your films plus the shared demo.

No accounts, because an account would be a lot of machinery for a demo
nobody wants to sign into. The id names a workspace, not a person: it is
generated in the browser, tied to nothing about you, and grants nothing.
It separates people who are cooperating, not people who are not.

A header rather than a cookie: a cookie would travel cross-origin from
Netlify to Cloud Run, which needs credentialed CORS, which rules out the
wildcard origin that keeps deploy previews working.

Two things are deliberately still shared, and worth knowing:

- **The bundled demo film.** Everyone sees Project Aurora, and analysing
  it updates it for everyone. Uploading your own screenplay gives you a
  private project; `reset-demo` restores Aurora without touching uploads.
- **One analysis at a time.** The runner allows a single run per
  deployment, and the service is pinned to one instance. A second person
  starting one while yours is running is told so rather than queued.
  Correct on a single vCPU, where two concurrent analyses would make
  both slow enough to hit their timeouts.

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

Open http://localhost:5173. The dev script pins that port with
`--strictPort`, so a second `npm run dev` fails loudly instead of quietly
starting a duplicate server on 5174 and leaving you editing one while
looking at the other.

## Deployment

Backend on **Render** (`render.yaml`), frontend on **Netlify**
(`netlify.toml`). Both files are committed and contain no secrets.

### Backend (Google Cloud Run)

`backend/Dockerfile` builds it; one command deploys it:

```bash
cd backend
gcloud run deploy prime-ai-backend --source .   --region us-east1 --allow-unauthenticated   --service-account prime-ai-backend@<project>.iam.gserviceaccount.com   --cpu 1 --memory 1Gi --no-cpu-throttling --max-instances 1
```

Four flags carry real weight:

- **`--no-cpu-throttling`.** Cloud Run normally allocates CPU only while
  a request is being handled. An analysis is a background task started by
  a POST that returns immediately, so without this the work is frozen the
  moment the response is sent.
- **`--max-instances 1`.** The runner holds "an analysis is in progress"
  in process memory. A second instance would have its own copy and could
  start a concurrent run neither knows about.
- **`--service-account`.** On Cloud Run the service *is* the identity, so
  Application Default Credentials work with no key file at all. Nothing
  like `GOOGLE_CREDENTIALS_JSON` is needed here; it exists only for hosts
  that cannot attach an identity.
- **`--memory 1Gi`.** Measured at 142MB during a full run, so this is
  headroom rather than a requirement.

Set `DATABASE_URL`, `PARALLEL_API_KEY` and `PRIME_AI_ALLOWED_ORIGINS`
with `--env-vars-file` so secrets never appear in shell history.

### Why not Render's free tier

Recorded because it cost real time to establish. The free instance gives
0.1 CPU, and while Gemini calls are network-bound, ADK does substantial
local work between them. Measured on the deployed instance: an identical
single Gemini call took **2.3x longer than local**, and the Studio
Director's planner **exceeded its 90-second budget** where it takes
15-20s locally. The container was then recycled mid-analysis.

What it was *not*, each ruled out by measurement rather than argument:
memory held flat at **142.7MB of 512** throughout, concurrency was
already **1**, and a single Gemini call in that same container succeeded
in 3.5s. `render.yaml` is kept in the repository and still works for
serving the API; it simply cannot complete an analysis.

### Backend (Render, alternative)

New > Blueprint, point it at this repository, then set the values marked
`sync: false`:

| Variable | Value |
|---|---|
| `GOOGLE_CLOUD_PROJECT` | your GCP project id |
| `GOOGLE_CREDENTIALS_JSON` | the entire service-account key JSON |
| `PARALLEL_API_KEY` | from platform.parallel.ai |
| `DATABASE_URL` | Neon's **pooled** connection string |
| `PRIME_AI_ALLOWED_ORIGINS` | comma-separated frontend origins, or leave unset to allow any |

Two things that are easy to get wrong:

**Authentication.** Locally, Vertex AI uses `gcloud auth
application-default login`. A container has no gcloud and no browser, and
the Google libraries only accept a *file* path via
`GOOGLE_APPLICATION_CREDENTIALS`. So the key JSON is pasted into
`GOOGLE_CREDENTIALS_JSON` and `config.py` writes it to disk at import,
before anything Google-shaped loads. The service account needs the
**Vertex AI User** role.

**Storage.** Render's filesystem is ephemeral, so a SQLite file written
beside the code is erased by every deploy and every restart, taking
uploaded screenplays and completed analyses with it. Render's own answer
is a persistent disk, which forces a paid instance type; a **free Neon
Postgres** does the same job for nothing, which is why `DATABASE_URL`
exists.

Create a Neon project, copy the **pooled** connection string (its host
contains `-pooler`, and a free project allows very few direct
connections), and set it as `DATABASE_URL`. The schema is created on
boot; there is nothing to migrate.

**Put the Render service and the Neon project in the same region.** This
is a requirement, not a nicety. The store is chatty by design - one
overview request issues 14 queries - so round-trip latency multiplies:

| Round trip | One overview request |
|---|---|
| 180 ms (laptop to a hosted DB) | 2.5 s |
| 20 ms (same continent) | 0.28 s |
| 2 ms (same region) | 0.03 s |

Measured, not estimated. At 180ms an analysis exceeded the whole-run
ceiling and was cancelled; co-located it is unaffected.

Every Render region has an exact Neon match except London, which has no
Render counterpart, and a Neon project's region cannot be changed after
it is created:

| Render | Neon |
|---|---|
| Virginia | `aws-us-east-1` |
| Ohio | `aws-us-east-2` |
| Oregon | `aws-us-west-2` |
| Frankfurt | `aws-eu-central-1` |
| Singapore | `aws-ap-southeast-1` |

This deployment uses **Virginia** on both sides.

Unrelated to region, and more visible than any of it: a free Render
instance sleeps after about 15 minutes idle and takes roughly 50 seconds
to answer the first request afterwards. Worth saying so wherever you
share the link, because a cold start reads as a broken app.

For the same reason, leave `DATABASE_URL` **unset locally** so the app
uses SQLite. To exercise the Postgres path from a dev machine, set
`PRIME_AI_TEST_DATABASE_URL` instead and run
`pytest tests/test_postgres_backend.py`, which reaches the database only
for the tests. The store is one small class with two dialects, so the
backends cannot drift: see `persistence/repository.py`.

A database is not an AI service, so this sits inside the rules'
allowance for "non-AI third-party services (hosting, databases,
frameworks)".

Also note the Cloud Run service **scales to zero when idle**, so the first
request after a quiet period takes ~50s to cold start. An analysis takes
about two minutes on top of that, and the request timeout does not apply
because the run is kicked off in the background and progress arrives over
SSE.

Memory fits: measured locally after several analysis runs, the backend
holds 88MB resident and 141MB private, against the free tier's 512MB.
Dependencies install to roughly 120MB on Linux.

### Frontend (Netlify)

Point Netlify at the repository; `netlify.toml` sets the base directory,
build command and publish path. Set one environment variable:

```
VITE_BACKEND_URL=https://<your-render-service>.onrender.com
```

Vite inlines this at **build** time, not run time, so changing it requires
a redeploy to take effect. The SPA redirect in `netlify.toml` is not
optional: without it every URL except `/` returns 404 on a hard refresh,
because Netlify looks for a file at `/budget` and never reaches the
router.

### Order

Deploy the backend first, take its URL for `VITE_BACKEND_URL`, then deploy
the frontend and put its URL in `PRIME_AI_ALLOWED_ORIGINS`. Check
`https://<backend>/health` before debugging the frontend: it reports
whether Parallel is actually configured, which is the failure most easily
mistaken for a broken UI.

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
- Deployed on Render (backend) and Netlify (frontend)
- MIT licensed

## Known limitations

Stated plainly rather than discovered by a judge:

- **Finance still states figures it has not persisted.** The divergence
  check catches and labels it, so the UI stays truthful, but the agent
  should call `build_budget` before quoting a total.
- **Post-production is planning only.** Prime AI plans a shoot, it does
  not observe one, so there is no capture data and the app says so rather
  than inventing progress.

See `docs/decisions.md` for the full decision log.

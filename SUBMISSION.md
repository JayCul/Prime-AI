# Prime AI — Devpost submission

Everything Devpost asks for, in the order its form asks for it. Paste the
sections into the corresponding fields.

---

## Elevator pitch

> An autonomous film studio. Give it a screenplay, get a shooting
> schedule, a budget, and an honest list of what is still missing.

---

## Inspiration

Pre-production is where films quietly die. A screenplay has to become a
scene breakdown, a cast list, a location plan, a shooting schedule and a
budget, and each of those depends on the ones before it. Change one
thing on a Tuesday and the whole structure moves. That work is done by
people under time pressure, in spreadsheets, and it is exactly the shape
of problem a team of agents should be good at: many specialisms, one
shared state, and a human who must stay in charge of the consequential
calls.

## What it does

Prime AI is an autonomous film studio. You give a Studio Director an
objective in plain English. It decides which specialists the job needs,
calls them, and reconciles what they report into one assessment.

Give it a screenplay and it will:

- break it into scenes, characters and locations
- derive production requirements, complexity and risks
- research permits, locations and weather **on the live web, with real
  citations**
- build a shooting schedule grouped by location to minimise company moves
- cost that schedule into a budget
- report a production readiness percentage and the blocking issues behind it

Then the **crisis demo**: inject a real disruption — the lead actor
becomes unavailable, the location is released early, severe weather is
forecast — all landing on a day the schedule actually uses. The agents
re-plan, re-cost, check continuity against established facts, and put a
recommendation in front of you. Nothing changes until you approve it.

## How we built it

Seven agents on Google ADK's graph `Workflow` engine:

```
START -> director_planner -> script_ingest -> persist_breakdown
            |
    +-------+-------+
 creative  production  research     (concurrent)
    +-------+-------+
            v
      analysis_done (JoinNode)
            v
       scheduling -> finance -> director_synthesis
```

- **Gemini 2.5 Pro** for the Director's planning and synthesis, **2.5
  Flash** for the specialists. Eight Pro agents in sequence is far too
  slow for a live demo.
- **Parallel's Search API** for research. It is load-bearing, not
  decorative: the Research Agent refuses to save a finding that has no
  real source URL, and reports "I could not check" rather than answering
  from memory when the key is missing.
- FastAPI + Server-Sent Events, so the agent collaboration streams into
  the UI as it happens rather than appearing when everything finishes.
- React 19 + TypeScript, SQLite locally and Postgres in deployment behind
  one repository interface.
- Deployed on **Cloud Run** with a frontend on Netlify and a Neon
  Postgres co-located in the same region.

## Data sources

- **The user's own screenplay** — PDF, .txt or .fountain, uploaded or
  pasted. Every scene, character and location is derived from that text.
- **The live web via Parallel Search** — permits, location logistics,
  coastal weather. Every finding stores its source URLs and the UI links
  them.
- **A bundled demo film, Project Aurora** — hand-authored, clearly
  labelled as fiction in the code, with deliberately planted problems so
  the crisis demo has something real to solve.

Nothing else. Where data is missing, the app says so instead of inventing
it: an uploaded screenplay gets no invented day rates, and Finance is told
that a zero rate card means it lacks the data and must say so.

## Challenges we ran into

Four bugs worth naming, because each changed the architecture:

**Agents starved of the data they were asked to analyse.** An ADK
`LlmAgent` returns its result through session state, not as a node output
event, so the runner could only persist the screenplay breakdown after
the whole graph had finished. Scheduling ran at 07:17:28, Finance at
07:17:36, the Director synthesised at 07:17:55 — and the scenes were not
written until 07:18:06. All three queried an empty database and
truthfully reported having no scenes. Persisting is now a graph node, on
the critical path where the data dependency actually is.

**A slow agent killed the whole run.** ADK enforces a node timeout by
raising, and that exception aborts the entire graph. Finance timing out
took the objective with it — no synthesis, no readiness figure — in one
run out of three. Each agent now runs under its own deadline and degrades
to partial work, and the report says which specialist did not finish.

**The Director could not see what it was asked to verify.** It reported
"we have no schedule, locations, or cast" while a three-day schedule sat
in the database, because nothing in its toolset could observe one. Same
state, before and after: 5% ready and wrong, then 40% ready and right.

**Fixed row ids collided across films.** The store is keyed by
(collection, id), so a second project's agents overwrote the first's.
Found three times — agent rosters, crisis constraints, accumulating risks
— and now has a test file dedicated to catching the fourth.

**A free container could not run the agents at all.** Deployed to a
0.1-CPU instance, an identical single Gemini call took 2.3x longer than
local and the Studio Director's planner blew past its 90-second budget,
so the platform recycled the container mid-analysis. It was tempting to
blame memory: resident memory turned out to be flat at 142.7MB of 512
throughout, and the fix was moving to Cloud Run, where the same call
takes 1.14s and a full analysis finishes in 234 seconds.

## Accomplishments we're proud of

The honesty principle, enforced in code rather than asserted in a README.
If the UI says an agent found something, that finding is in the database.
Beyond that, the runner **cross-checks what agents claimed against what
they stored** and posts a visible warning on divergence. It fires in
practice:

> Finance reported $41,800 but the saved budget is $39,600. The figure
> was not persisted, so the saved budget is authoritative.

Most agent demos would have shown the $41,800 and nobody would have known.

## Using it with other people

The hosted demo is one deployment that several people open at once. Each
browser gets an anonymous workspace id, so uploaded screenplays are
private to whoever uploaded them, without anyone creating an account.
The bundled demo film stays shared, and one analysis runs at a time,
which is honest on a single vCPU where two would make both too slow to
finish.

## What we learned

That the hard part of a multi-agent system is not the agents. It is
making sure they are looking at the same, real, current state — and that
when one of them is wrong, the system notices instead of narrating
confidently past it. Every significant bug above was a variant of that.

## What's next

Casting and crew availability from real scheduling data, a proper diffing
view between schedule versions, and multi-user review so a producer and a
first AD can work the same board.

---

## Built With

`google-adk` · Gemini 2.5 Pro · Gemini 2.5 Flash · Vertex AI ·
`parallel-web` (Parallel Search API) · FastAPI · Server-Sent Events ·
Python · React 19 · TypeScript · Vite · Google Cloud Run ·
Postgres (Neon) · SQLite · Netlify

---

## Submission checklist

| Requirement | Status |
|---|---|
| Public repository, open-source licence at top level | MIT, detected by GitHub |
| Runtime instructions in the repo | README, "Running it" and "Deployment" |
| Google Cloud package from the accepted list | `google-adk` |
| Partner product used **at runtime**, not just referenced | `parallel-web`; see `backend/tools/research_tools.py` |
| No non-Google AI models, frameworks or APIs at runtime | verified against both dependency files |
| Newly created within the contest period | first commit 28 Aug 2026 |
| Platform: web | React app, deployed |
| Google Cloud used at runtime | Vertex AI (Gemini) and Cloud Run |
| Hosted project URL | https://prime-ai.jayshub.xyz (also https://prymeai.netlify.app) |
| Demo video, max 3 minutes, YouTube or Vimeo, English | **you must record it** |
| Text description | this document |

### For a judge with no screenplay to hand

`samples/the-drowned-bell.txt` in this repository is original, written
for this purpose, and exercises every stage: upload it on New analysis.
It also carries a planted continuity error for the recovery flow to
catch.

The backend is on Cloud Run and scales to zero, so the very first
request after a quiet spell takes a few seconds to start the container.
The interface says so while it happens rather than looking broken.

### Where Parallel is used at runtime

For a judge checking the partner requirement quickly:

- `backend/tools/research_tools.py` — constructs `AsyncParallel` and calls
  `client.search(...)` during an analysis
- the Research page lists every finding with its real source URLs
- `/health` reports `parallel_configured`, so a missing key surfaces as a
  visible "not configured" state rather than silently fabricated research

# Decision log

Decisions made where the brief left room, with the reasoning, so they can
be revisited rather than rediscovered.

## 1. Parallel retrieves; Gemini reasons

The hackathon rules permit only Google Cloud AI for models and agent
frameworks ("No other AI models, agent frameworks, or AI APIs are
permitted, regardless of vendor"). The Parallel track separately requires
actively calling the **Search API** at runtime via the official SDK.

So the split is: Parallel supplies retrieval and citations; every act of
reasoning, planning and synthesis is Gemini on Vertex AI. We deliberately
do **not** use Parallel's Task API "Deep Research" agent as a reasoning
substitute. It blurs the model-restriction line, and it runs seconds to
hours, which would break a live demo.

## 2. Orchestration on ADK's graph `Workflow`, with a mandatory `JoinNode`

`ParallelAgent` is deprecated in ADK 2.8 in favour of `Workflow`, so the
obvious primitive was the wrong one.

The Phase 1 spike (`backend/spikes/workflow_spike.py`) found that wiring
two specialists directly into a synthesis node makes synthesis run **once
per inbound edge** - it executed twice. In production that would double
every Gemini Pro synthesis call and could yield two conflicting
assessments for one objective. `JoinNode` waits for all predecessors,
fires once, and hands downstream an output dict keyed by node name, which
is exactly the shape the Director needs.

Verified on the installed version: fan-out is genuinely concurrent
(1.73s of workflow time where sequential would be >= 3.2s).

## 3. Structured output arrives via `output_key`, not node events

Discovered by running it: LlmAgent-backed nodes deliver their structured
result into **session state** under `output_key`, not as a node output
event. Only the `JoinNode` surfaced an event output.

Relying on event outputs silently lost every specialist brief and the
readiness assessment (observed: `tasks_completed` stuck at 0, no
readiness figure). `orchestration/runner.py` now reads session state as
the authoritative source after the run and treats event outputs as a
supplement.

## 4. Agent status must always reset

Related to the above: agents were left showing "working" forever after a
run. A stuck spinner is a lie about what the system is doing, so
`_reset_all_agents()` runs in a `finally` block regardless of how the run
ended.

## 5. Model split: Pro for the Director, Flash for specialists

A single Pro turn with ~10 tool calls measured 40-60s. With several
specialists that is far too slow for a three-minute demo. Planning and
synthesis are the judgement-heavy steps and there are only two per
objective, so those stay on Pro; specialists do structured extraction on
Flash. Both configurable via env.

## 6. Persistence: typed document store over SQLite

The domain models are already Pydantic, access is overwhelmingly "every X
for this project", and the project is time-boxed, so each model is stored
as validated JSON in one table rather than mapped relationally.

The tradeoff: no SQL querying, no referential integrity, in exchange for
near-zero mapping code and no migrations. Everything above talks to
`Repository`, so that is the seam to replace. Cloud Run runs
single-instance as a result.

## 7. SSE, not request/response

The live agent collaboration *is* the product. A synchronous API renders
nothing until the whole turn finishes, which would hide the entire demo.
Events are persisted first and broadcast second, so a mid-run crash still
leaves an accurate timeline.

## 8. The UI may only show state that really changed

Brief S31. Read endpoints return persisted state and nothing else; agents
mutate that state exclusively through tools. This is why the Agents page
greys out specialists not yet wired into the graph and labels them
"planned" rather than "online" - the map must not imply capability that
does not exist yet.

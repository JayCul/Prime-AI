import type { AgentEvent, AgentInfo, ContinuityIssue, ProductionRisk, ProjectOverview, Scene } from "../types/domain";

const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8100";

/** A sentinel the backend resolves to whichever film is in focus.
 *
 *  Every project-scoped request goes through it, so switching projects
 *  changes nothing about the requests the UI makes and no component can
 *  hold a stale id that outlives a switch. */
const PROJECT = "active";

/** Poll intervals, in one place rather than scattered as magic numbers
 *  across components that each picked their own. */
export const POLL = {
  status: 2500,
  decisions: 4000,
  page: 5000,
} as const;

/** An anonymous workspace id, so several people can use the hosted demo
 *  at once without seeing or overwriting each other's films.
 *
 *  Stored rather than generated per load, so a refresh keeps you in your
 *  own workspace. Sent as a header, not a cookie: a cookie would have to
 *  travel cross-origin from Netlify to Cloud Run, which requires
 *  credentialed CORS and rules out the wildcard origin that keeps deploy
 *  previews working. */
const VISITOR_KEY = "prime-ai.visitor";

function visitorId(): string {
  try {
    let id = localStorage.getItem(VISITOR_KEY);
    if (!id) {
      id = (crypto.randomUUID?.() ?? String(Math.random()).slice(2)).replace(/-/g, "");
      localStorage.setItem(VISITOR_KEY, id);
    }
    return id;
  } catch {
    // Private windows and blocked storage both throw. Falling back to a
    // per-session id is worse than a persistent one but far better than
    // sharing a workspace with every other visitor.
    return "session";
  }
}

export function authHeaders(): Record<string, string> {
  return { "X-Prime-AI-Visitor": visitorId() };
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`, { headers: authHeaders() });
  if (!res.ok) throw new Error(`${path} failed: HTTP ${res.status}`);
  return res.json() as Promise<T>;
}

export const getOverview = () => getJson<ProjectOverview>(`/api/projects/${PROJECT}`);
export const getScenes = () => getJson<Scene[]>(`/api/projects/${PROJECT}/scenes`);
export const getAgents = () => getJson<AgentInfo[]>(`/api/projects/${PROJECT}/agents`);
export const getContinuity = () => getJson<ContinuityIssue[]>(`/api/projects/${PROJECT}/continuity`);
export const getRisks = () => getJson<ProductionRisk[]>(`/api/projects/${PROJECT}/risks`);
export const getEvents = () => getJson<AgentEvent[]>(`/api/events?limit=200`);
export const getStatus = () =>
  getJson<{ objective_running: boolean; last_completed_run_id: string | null }>(`/api/status`);

export interface ProjectSummary {
  id: string;
  name: string;
  codename: string;
  genre: string;
  is_demo: boolean;
  is_active: boolean;
  screenplay_ingested: boolean;
  source_file: string;
  created_at: string;
  scenes: number;
  analyses: number;
}

export const getProjects = () =>
  getJson<{ active_project_id: string; projects: ProjectSummary[] }>(`/api/projects`);

export async function activateProject(projectId: string) {
  const res = await fetch(`${BASE}/api/projects/${projectId}/activate`, { method: "POST", headers: authHeaders() });
  if (!res.ok) {
    // 409 while a run is in flight carries an explanation worth showing.
    const detail = await res.json().catch(() => null);
    throw new Error(detail?.detail || `Could not switch project (HTTP ${res.status})`);
  }
  return res.json() as Promise<{ activated: boolean; project_id: string; name: string }>;
}

export async function submitObjective(text: string) {
  const res = await fetch(`${BASE}/api/objectives`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new Error(`objective failed: HTTP ${res.status}`);
  return res.json() as Promise<{ accepted: boolean; reason?: string }>;
}

/**
 * Subscribes to the live agent event stream. Returns an unsubscribe fn.
 * EventSource reconnects on its own, and the backend replays recent
 * history on connect, so a dropped connection self-heals.
 */
export function subscribeToEvents(onEvent: (event: AgentEvent) => void): () => void {
  // EventSource cannot send custom headers, so the workspace id travels
  // as a query parameter here. Without it the stream would replay the
  // shared workspace's events into someone's private one.
  const source = new EventSource(`${BASE}/api/stream?visitor=${encodeURIComponent(visitorId())}`);
  source.addEventListener("agent", (e) => {
    try {
      onEvent(JSON.parse((e as MessageEvent).data) as AgentEvent);
    } catch {
      // A malformed frame should not kill the stream.
    }
  });
  return () => source.close();
}

export interface AnalysisRun {
  id: string;
  objective_text: string;
  source_label: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  readiness_percent: number | null;
  summary: string;
  blocking_issues: string[];
  agents_run: string[];
  error: string;
}

export interface ScriptStatus {
  has_screenplay: boolean;
  characters: number;
  preview: string;
  source_name: string;
  is_demo: boolean;
}

export const getRuns = () => getJson<AnalysisRun[]>(`/api/runs`);
export const getScriptStatus = () => getJson<ScriptStatus>(`/api/script/status`);

export async function cancelObjective() {
  const res = await fetch(`${BASE}/api/objectives/cancel`, { method: "POST", headers: authHeaders() });
  if (!res.ok) throw new Error(`cancel failed: HTTP ${res.status}`);
  return res.json() as Promise<{ cancelled: boolean }>;
}

export async function uploadScript(file: File) {
  const form = new FormData();
  form.append("file", file);
  // Headers, but NOT Content-Type: the browser must set that itself so
  // the multipart boundary is correct.
  const res = await fetch(`${BASE}/api/script/upload`, {
    method: "POST",
    headers: authHeaders(),
    body: form,
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    // FastAPI puts the human-readable reason in `detail`; surfacing it is
    // the difference between "upload failed" and "that PDF is a scan".
    throw new Error(body?.detail || `Upload failed (HTTP ${res.status})`);
  }
  return body as { uploaded: boolean; filename: string; characters: number; preview: string };
}

export async function clearScript() {
  const res = await fetch(`${BASE}/api/script`, { method: "DELETE", headers: authHeaders() });
  if (!res.ok) throw new Error(`clear failed: HTTP ${res.status}`);
  return res.json();
}

export interface Decision {
  id: string;
  title: string;
  summary: string;
  evidence: string[];
  agents_consulted: string[];
  impact_summary: string;
  cost_delta: number;
  schedule_delta_days: number;
  status: string;
  requires_human_approval: boolean;
  created_at: string;
}

export interface CrisisStatus {
  crisis_active: boolean;
  disruptions: string[];
  has_schedule: boolean;
}

export const getDecisions = () => getJson<Decision[]>(`/api/decisions`);
export const getCrisisStatus = () => getJson<CrisisStatus>(`/api/crisis/status`);

export async function resolveDecision(id: string, approved: boolean, note = "") {
  const res = await fetch(`${BASE}/api/decisions/${id}/resolve`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ approved, note }),
  });
  if (!res.ok) throw new Error(`resolve failed: HTTP ${res.status}`);
  return res.json();
}

export async function simulateCrisis() {
  const res = await fetch(`${BASE}/api/crisis/simulate`, { method: "POST", headers: authHeaders() });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Crisis failed (HTTP ${res.status})`);
  return body as { day_number: number; date: string; disruptions: string[]; affected_scenes: number[] };
}

export async function startRecovery() {
  const res = await fetch(`${BASE}/api/recovery`, { method: "POST", headers: authHeaders() });
  if (!res.ok) throw new Error(`recovery failed: HTTP ${res.status}`);
  return res.json() as Promise<{ accepted: boolean; reason?: string }>;
}

export async function clearCrisis() {
  const res = await fetch(`${BASE}/api/crisis/clear`, { method: "POST", headers: authHeaders() });
  if (!res.ok) throw new Error(`clear failed: HTTP ${res.status}`);
  return res.json();
}

export async function resetDemo() {
  const res = await fetch(`${BASE}/api/crisis/reset-demo`, { method: "POST", headers: authHeaders() });
  if (!res.ok) throw new Error(`reset failed: HTTP ${res.status}`);
  return res.json();
}

export async function pasteScript(text: string, title = "Pasted screenplay") {
  const res = await fetch(`${BASE}/api/script/paste`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify({ text, title }),
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body?.detail || `Paste failed (HTTP ${res.status})`);
  return body as { uploaded: boolean; filename: string; characters: number; preview: string };
}

// --- endpoints that pages previously fetched raw ----------------------

export interface ScheduleDayView {
  day_number: number;
  shoot_date: string | null;
  location_name: string;
  scene_numbers: number[];
  cast_names: string[];
  estimated_cost: number;
}
export interface ScheduleView {
  exists: boolean;
  version?: number;
  versions: number;
  rationale?: string;
  days: ScheduleDayView[];
  total_estimated_cost?: number;
}

export interface ResearchSourceView { title: string; url: string; excerpt: string }
export interface ResearchFindingView {
  id: string;
  query: string;
  summary: string;
  sources: ResearchSourceView[];
  suitability_score: number | null;
  pros: string[];
  risks: string[];
}

export interface PostProductionView {
  has_data: boolean;
  has_schedule?: boolean;
  total_scenes?: number;
  scheduled_scenes?: number;
  unscheduled_scenes?: { number: number; heading: string; location?: string; complexity?: number }[];
  vfx_scenes?: { number: number; heading: string; requirements?: string[] }[];
  audio_scenes?: { number: number; heading: string; requirements?: string[] }[];
  unresolved_continuity?: {
    id: string; title: string; scene_number: number | null; severity: string; recommendation: string;
  }[];
  capture_tracking_available?: boolean;
}

export const getSchedule = () => getJson<ScheduleView>(`/api/projects/${PROJECT}/schedule`);
export const getResearch = () => getJson<ResearchFindingView[]>(`/api/projects/${PROJECT}/research`);
export const getPostProduction = () => getJson<PostProductionView>(`/api/projects/${PROJECT}/post-production`);
export const getHealth = () => getJson<{ parallel_configured: boolean }>(`/health`);

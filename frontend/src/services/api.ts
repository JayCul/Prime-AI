import type { AgentEvent, AgentInfo, ContinuityIssue, ProductionRisk, ProjectOverview, Scene } from "../types/domain";

const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8100";
const PROJECT = "aurora";

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${BASE}${path}`);
  if (!res.ok) throw new Error(`${path} failed: HTTP ${res.status}`);
  return res.json() as Promise<T>;
}

export const getOverview = () => getJson<ProjectOverview>(`/api/projects/${PROJECT}`);
export const getScenes = () => getJson<Scene[]>(`/api/projects/${PROJECT}/scenes`);
export const getAgents = () => getJson<AgentInfo[]>(`/api/projects/${PROJECT}/agents`);
export const getContinuity = () => getJson<ContinuityIssue[]>(`/api/projects/${PROJECT}/continuity`);
export const getRisks = () => getJson<ProductionRisk[]>(`/api/projects/${PROJECT}/risks`);
export const getEvents = () => getJson<AgentEvent[]>(`/api/events?limit=200`);
export const getStatus = () => getJson<{ objective_running: boolean }>(`/api/status`);

export async function submitObjective(text: string) {
  const res = await fetch(`${BASE}/api/objectives`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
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
  const source = new EventSource(`${BASE}/api/stream`);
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
}

export const getRuns = () => getJson<AnalysisRun[]>(`/api/runs`);
export const getScriptStatus = () => getJson<ScriptStatus>(`/api/script/status`);

export async function cancelObjective() {
  const res = await fetch(`${BASE}/api/objectives/cancel`, { method: "POST" });
  if (!res.ok) throw new Error(`cancel failed: HTTP ${res.status}`);
  return res.json() as Promise<{ cancelled: boolean }>;
}

export async function uploadScript(file: File) {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${BASE}/api/script/upload`, { method: "POST", body: form });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    // FastAPI puts the human-readable reason in `detail`; surfacing it is
    // the difference between "upload failed" and "that PDF is a scan".
    throw new Error(body?.detail || `Upload failed (HTTP ${res.status})`);
  }
  return body as { uploaded: boolean; filename: string; characters: number; preview: string };
}

export async function clearScript() {
  const res = await fetch(`${BASE}/api/script`, { method: "DELETE" });
  if (!res.ok) throw new Error(`clear failed: HTTP ${res.status}`);
  return res.json();
}

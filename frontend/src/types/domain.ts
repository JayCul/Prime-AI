/**
 * Mirrors backend/domain/models.py. Kept hand-written rather than
 * generated: the surface is small enough that a generator would be more
 * machinery than it saves, and these are the types the whole UI leans on.
 */

export type AgentRole =
  | "studio_director"
  | "creative"
  | "production"
  | "research"
  | "continuity"
  | "scheduling"
  | "finance";

export type AgentStatus = "online" | "working" | "waiting" | "blocked" | "failed";

export type Severity = "low" | "medium" | "high" | "critical";

export interface AgentEvent {
  id: string;
  created_at: string;
  project_id: string;
  type: string;
  actor: AgentRole | null;
  message: string;
  task_id: string | null;
  tool_name: string | null;
  duration_ms: number | null;
  detail: Record<string, unknown>;
}

export interface AgentInfo {
  id: string;
  role: AgentRole;
  display_name: string;
  status: AgentStatus;
  tasks_completed: number;
  tasks_failed: number;
  last_action: string;
}

export interface Scene {
  id: string;
  number: number;
  heading: string;
  synopsis: string;
  int_ext: string;
  time_of_day: string;
  location_id: string | null;
  character_ids: string[];
  props: string[];
  page_count: number;
  complexity: number;
  special_requirements: string[];
  depends_on_scene_numbers: number[];
  weather_sensitive: boolean;
}

export interface BudgetItem {
  id: string;
  category: string;
  description: string;
  amount: number;
}

export interface Budget {
  id: string;
  version: number;
  total_approved: number;
  projected: number;
  items: BudgetItem[];
  is_estimate: boolean;
  notes: string;
}

export interface ContinuityIssue {
  id: string;
  scene_number: number | null;
  title: string;
  established: string;
  conflict: string;
  severity: Severity;
  recommendation: string;
  status: string;
}

export interface ProductionRisk {
  id: string;
  title: string;
  description: string;
  severity: Severity;
  mitigation: string;
  resolved: boolean;
}

export interface ProjectOverview {
  project: {
    id: string;
    name: string;
    codename: string;
    genre: string;
    logline: string;
    total_budget: number;
    target_shoot_days: number;
    is_demo: boolean;
    screenplay_source_name: string;
    screenplay_ingested: boolean;
  };
  counts: {
    scenes: number;
    locations: number;
    characters: number;
    open_continuity_issues: number;
    active_risks: number;
    pending_decisions: number;
  };
  /** How much real content sits behind each sidebar route, keyed by path.
   *  Absent or zero means the section is empty, and no badge is shown. */
  nav_counts: Record<string, number>;
  budget: Budget | null;
  budget_derived: { contingency: number; utilization: number } | null;
  schedule: unknown | null;
}

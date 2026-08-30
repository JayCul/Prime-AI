import type { AgentEvent, AgentInfo } from "../../types/domain";
import ActivityFeed from "../activity/ActivityFeed";

// The graph as actually wired in backend/orchestration/workflow.py.
// Agents not in the graph are shown as planned so the map never implies
// capability that does not exist.
//
// This listed only three roles long after the rest were wired, so the
// page dimmed agents that were demonstrably doing work: Research reaches
// the live web, Scheduling builds the shooting schedule, Finance costs
// it, and Continuity runs in the recovery graph.
const WIRED = new Set([
  "studio_director",
  "creative",
  "production",
  "research",
  "scheduling",
  "finance",
  "continuity",
]);

// Which graph each specialist is called from. The point of the model is
// that specialists are summoned when the work needs them, not run on
// every objective, and only this page can say so.
const CALLED_WHEN: Record<string, string> = {
  creative: "Called on every analysis, once the screenplay is broken down",
  production: "Called on every analysis, alongside Creative and Research",
  research: "Called on every analysis, and reaches the live web for citations",
  scheduling: "Called once scenes and locations exist, and again on every re-plan",
  finance: "Called after the schedule, because it costs what the schedule implies",
  continuity: "Called during crisis recovery, when moving days can contradict the script",
};

export default function AgentsPage({ events, agents }: { events: AgentEvent[]; agents: AgentInfo[] }) {
  const director = agents.find((a) => a.role === "studio_director");
  const specialists = agents.filter((a) => a.role !== "studio_director");

  const card = (agent: AgentInfo) => {
    const wired = WIRED.has(agent.role);
    return (
      <div key={agent.id} className="panel" style={{ opacity: wired ? 1 : 0.55 }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
          <strong style={{ fontSize: 13.5 }}>{agent.display_name}</strong>
          <span className={`pill ${agent.status}`}>
            <span className="dot" />
            {wired ? agent.status : "planned"}
          </span>
        </div>
        <div style={{ fontSize: 11.5, color: "var(--text-dim)", marginTop: 8 }}>
          {agent.last_action || (wired ? "Idle" : "Not yet wired into the graph")}
        </div>
        {CALLED_WHEN[agent.role] && (
          <div style={{ fontSize: 11, color: "var(--text-dim)", marginTop: 6, lineHeight: 1.5 }}>
            {CALLED_WHEN[agent.role]}
          </div>
        )}
        <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 6 }}>
          completed {agent.tasks_completed} · failed {agent.tasks_failed}
        </div>
      </div>
    );
  };

  return (
    <div className="stack">
      <div className="stack-main">
        {director && (
          <div>
            <p className="panel-title">Orchestrator</p>
            <p
              style={{
                fontSize: 12.5,
                color: "var(--text-muted)",
                lineHeight: 1.6,
                margin: "0 0 12px",
                maxWidth: 620,
              }}
            >
              You give the Studio Director an objective. It decides which specialists the
              job needs, calls them, and reconciles what they report into one answer.
            </p>
            {card(director)}
          </div>
        )}
        <div>
          <p className="panel-title">Specialists</p>
          <p
            style={{
              fontSize: 12.5,
              color: "var(--text-muted)",
              lineHeight: 1.6,
              margin: "0 0 12px",
              maxWidth: 620,
            }}
          >
            Each one owns a single craft and is summoned only when the work calls for it.
            They read and write the same project state, so what they claim here is what
            the rest of the application shows.
          </p>
          <div className="grid grid-3">{specialists.map(card)}</div>
        </div>
      </div>
      <div className="panel activity-dock">
        <div className="dock-head">
          <p className="panel-title" style={{ margin: 0 }}>
            Live activity
          </p>
          {events.length > 0 && (
            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
              {events.length} event{events.length === 1 ? "" : "s"}
            </span>
          )}
        </div>
        <div className="activity-dock-body">
          <ActivityFeed events={events} limit={80} />
        </div>
      </div>
    </div>
  );
}

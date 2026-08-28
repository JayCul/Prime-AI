import type { AgentEvent, AgentInfo } from "../../types/domain";
import ActivityFeed from "../activity/ActivityFeed";

// The graph as actually wired in backend/orchestration/workflow.py.
// Agents not yet in the graph are shown as planned so the map does not
// imply capability that does not exist yet.
const WIRED = new Set(["studio_director", "creative", "production"]);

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
        <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 6 }}>
          completed {agent.tasks_completed} · failed {agent.tasks_failed}
        </div>
      </div>
    );
  };

  return (
    <div className="grid" style={{ gridTemplateColumns: "1fr 380px", alignItems: "start" }}>
      <div className="grid" style={{ gap: 16 }}>
        {director && (
          <div>
            <p className="panel-title">Orchestrator</p>
            {card(director)}
          </div>
        )}
        <div>
          <p className="panel-title">Specialists</p>
          <div className="grid grid-3">{specialists.map(card)}</div>
        </div>
      </div>
      <div className="panel" style={{ maxHeight: "calc(100vh - 160px)", display: "flex", flexDirection: "column" }}>
        <p className="panel-title">Live activity</p>
        <ActivityFeed events={events} limit={60} />
      </div>
    </div>
  );
}

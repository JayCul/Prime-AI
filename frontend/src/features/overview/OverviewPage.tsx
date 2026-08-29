import type { AgentEvent, ProjectOverview } from "../../types/domain";
import { Loader } from "../../components/Loader";
import ActivityFeed from "../activity/ActivityFeed";

const money = (n: number) => `$${Math.round(n).toLocaleString()}`;

export default function OverviewPage({
  overview,
  events,
}: {
  overview: ProjectOverview | null;
  events: AgentEvent[];
}) {
  if (!overview) {
    return <Loader message="Loading Project Aurora..." />;
  }

  const { project, counts, budget, budget_derived } = overview;
  const utilization = budget_derived ? Math.round(budget_derived.utilization * 100) : 0;

  return (
    <div className="grid" style={{ gridTemplateColumns: "1fr 380px", alignItems: "start" }}>
      <div className="grid" style={{ gap: 16 }}>
        <div className="panel">
          <p className="panel-title">{project.codename}</p>
          <p style={{ margin: "0 0 16px", color: "var(--text-muted)", lineHeight: 1.65, maxWidth: 620 }}>
            {project.logline}
          </p>

          <div className="grid grid-3">
            <div>
              <span className="stat-label">Budget</span>
              <div className="stat-value accent">{budget ? money(budget.projected) : "-"}</div>
              <div className="stat-sub">
                of {money(project.total_budget)} approved
                {budget?.is_estimate && " · estimate"}
              </div>
              <div className={`meter ${utilization > 95 ? "danger" : ""}`}>
                <span style={{ width: `${Math.min(utilization, 100)}%` }} />
              </div>
            </div>
            <div>
              <span className="stat-label">Shooting days</span>
              <div className="stat-value">{project.target_shoot_days}</div>
              <div className="stat-sub">planned</div>
            </div>
            <div>
              <span className="stat-label">Scenes</span>
              <div className="stat-value">{counts.scenes}</div>
              <div className="stat-sub">across {counts.locations} locations</div>
            </div>
          </div>
        </div>

        <div className="grid grid-3">
          <div className="panel">
            <span className="stat-label">Open continuity issues</span>
            <div className={`stat-value ${counts.open_continuity_issues > 0 ? "danger" : "ok"}`}>
              {counts.open_continuity_issues}
            </div>
          </div>
          <div className="panel">
            <span className="stat-label">Active risks</span>
            <div className={`stat-value ${counts.active_risks > 2 ? "danger" : ""}`}>
              {counts.active_risks}
            </div>
          </div>
          <div className="panel">
            <span className="stat-label">Contingency</span>
            <div className="stat-value">
              {budget_derived ? money(budget_derived.contingency) : "-"}
            </div>
            <div className="stat-sub">remaining headroom</div>
          </div>
        </div>
      </div>

      <div className="panel" style={{ maxHeight: "calc(100vh - 160px)", display: "flex", flexDirection: "column" }}>
        <p className="panel-title">Agent activity</p>
        <ActivityFeed events={events} limit={40} />
      </div>
    </div>
  );
}

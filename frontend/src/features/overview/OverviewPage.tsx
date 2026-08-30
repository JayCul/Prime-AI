import { Link } from "react-router-dom";
import type { AgentEvent, ProjectOverview } from "../../types/domain";
import { Loader } from "../../components/Loader";
import ActivityFeed from "../activity/ActivityFeed";

const money = (n: number) => `$${Math.round(n).toLocaleString()}`;

function Chevron() {
  return (
    <svg viewBox="0 0 16 16" aria-hidden="true">
      <path
        d="M6 3l5 5-5 5"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/** The link under a stat that is not itself a whole tile. */
function StatCta({ to, children }: { to: string; children: React.ReactNode }) {
  return (
    <Link to={to} className="stat-cta">
      {children}
      <Chevron />
    </Link>
  );
}

/**
 * A headline number that is also the way into its detail page.
 *
 * The whole tile is the link rather than just the digits: a single
 * two-character target like "0" is an unfairly small thing to ask
 * someone to hit, and the arrow makes it discoverable that there is
 * somewhere to go at all.
 */
function StatLink({
  to,
  label,
  value,
  sub,
  tone,
  cta,
}: {
  to: string;
  label: string;
  value: string | number;
  sub?: string;
  tone?: "ok" | "danger" | "accent";
  cta: string;
}) {
  return (
    <Link to={to} className="panel stat-link" aria-label={cta}>
      <span className="stat-label">{label}</span>
      <div className={`stat-value${tone ? ` ${tone}` : ""}`}>{value}</div>
      {sub && <div className="stat-sub">{sub}</div>}
      <span className="stat-cta">
        {cta}
        <Chevron />
      </span>
    </Link>
  );
}

export default function OverviewPage({
  overview,
  events,
}: {
  overview: ProjectOverview | null;
  events: AgentEvent[];
}) {
  if (!overview) {
    return <Loader message="Loading project..." />;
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
              <StatCta to="/budget">Break down the budget</StatCta>
            </div>
            <div>
              <span className="stat-label">Shooting days</span>
              <div className="stat-value">{project.target_shoot_days}</div>
              <div className="stat-sub">planned</div>
              <StatCta to="/schedule">Open the schedule</StatCta>
            </div>
            <div>
              <span className="stat-label">Scenes</span>
              <div className="stat-value">{counts.scenes}</div>
              <div className="stat-sub">across {counts.locations} locations</div>
              <StatCta to="/script">Read the breakdown</StatCta>
            </div>
          </div>
        </div>

        <div className="grid grid-3">
          <StatLink
            to="/continuity"
            label="Open continuity issues"
            value={counts.open_continuity_issues}
            tone={counts.open_continuity_issues > 0 ? "danger" : "ok"}
            cta="Review the contradictions"
          />
          <StatLink
            to="/risks"
            label="Active risks"
            value={counts.active_risks}
            tone={counts.active_risks > 2 ? "danger" : undefined}
            cta="See each risk and its mitigation"
          />
          <StatLink
            to="/budget"
            label="Contingency"
            value={budget_derived ? money(budget_derived.contingency) : "-"}
            sub="remaining headroom"
            cta="See what is driving cost"
          />
        </div>
      </div>

      <div className="panel" style={{ maxHeight: "calc(100vh - 160px)", display: "flex", flexDirection: "column" }}>
        <p className="panel-title">Agent activity</p>
        <ActivityFeed events={events} limit={40} />
      </div>
    </div>
  );
}

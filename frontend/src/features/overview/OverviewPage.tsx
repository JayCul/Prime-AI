import { Link } from "react-router-dom";
import type { AgentEvent, ProjectOverview } from "../../types/domain";
import { Loader } from "../../components/Loader";
import ActivityFeed from "../activity/ActivityFeed";
import { money } from "../../lib/format";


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
  const overspend = (budget_derived?.contingency ?? 0) < 0;
  // The schedule the agents produced, as opposed to an approved target.
  const scheduledDays =
    (overview.schedule as { days?: unknown[] } | null)?.days?.length ?? 0;

  return (
    <div className="stack">
      <div className="stack-main">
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
              {/* Two different numbers, and showing the wrong one read as
                  "there is no schedule" on a film that had a nine-day one.
                  `target_shoot_days` is what a human APPROVED, and is zero
                  for every uploaded screenplay; the schedule the agents
                  actually built is what someone looking at this wants. */}
              <span className="stat-label">Shooting days</span>
              <div className="stat-value">
                {scheduledDays > 0 ? scheduledDays : project.target_shoot_days}
              </div>
              <div className="stat-sub">
                {scheduledDays > 0 ? "scheduled by the agents" : "planned"}
              </div>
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
          {/* A negative contingency is an overrun, not headroom. Labelling
              it "remaining headroom" while showing a minus sign asked the
              reader to reconcile two contradictory things. */}
          <StatLink
            to="/budget"
            label={overspend ? "Over budget by" : "Contingency"}
            value={budget_derived ? money(Math.abs(budget_derived.contingency)) : "-"}
            tone={overspend ? "danger" : undefined}
            sub={overspend ? "beyond what is approved" : "remaining headroom"}
            cta="See what is driving cost"
          />
        </div>
      </div>

      <div className="panel activity-dock">
        <div className="dock-head">
          <p className="panel-title" style={{ margin: 0 }}>
            Agent activity
          </p>
          {events.length > 0 && (
            <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
              {events.length} event{events.length === 1 ? "" : "s"}
            </span>
          )}
        </div>
        <div className="activity-dock-body">
          <ActivityFeed events={events} limit={60} />
        </div>
      </div>
    </div>
  );
}

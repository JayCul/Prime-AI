import type { ProjectOverview } from "../../types/domain";

const money = (n: number) => `$${Math.round(n).toLocaleString()}`;

export default function BudgetPage({ overview }: { overview: ProjectOverview | null }) {
  if (!overview?.budget) return <div className="empty">Loading budget…</div>;

  const { budget, budget_derived } = overview;
  const pct = budget_derived ? Math.round(budget_derived.utilization * 100) : 0;

  return (
    <div className="grid" style={{ gap: 16, maxWidth: 860 }}>
      <div className="panel">
        <p className="panel-title">
          Projected total {budget.is_estimate && "· estimate, not a quote"}
        </p>
        <div className="stat-value accent">{money(budget.projected)}</div>
        <div className="stat-sub">
          of {money(budget.total_approved)} approved · {money(budget_derived?.contingency ?? 0)} contingency
        </div>
        <div className={`meter ${pct > 95 ? "danger" : ""}`}>
          <span style={{ width: `${Math.min(pct, 100)}%` }} />
        </div>
        <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 6 }}>
          {pct}% utilised · version {budget.version}
        </div>
      </div>

      <div className="panel">
        <p className="panel-title">Cost drivers</p>
        {[...budget.items]
          .sort((a, b) => b.amount - a.amount)
          .map((item) => (
            <div
              key={item.id}
              style={{
                display: "flex",
                justifyContent: "space-between",
                gap: 12,
                padding: "9px 0",
                borderBottom: "1px solid var(--border-soft)",
              }}
            >
              <div>
                <div style={{ fontSize: 13 }}>{item.description}</div>
                <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                  {item.category}
                </span>
              </div>
              <strong className="mono" style={{ fontSize: 13 }}>{money(item.amount)}</strong>
            </div>
          ))}
      </div>
    </div>
  );
}

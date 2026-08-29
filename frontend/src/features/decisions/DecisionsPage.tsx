import { useCallback, useEffect, useState } from "react";
import { Loader } from "../../components/Loader";
import { POLL, getDecisions, resolveDecision } from "../../services/api";
import type { Decision } from "../../services/api";

const money = (n: number) =>
  `${n >= 0 ? "+" : "-"}$${Math.abs(Math.round(n)).toLocaleString()}`;

const STATUS: Record<string, string> = {
  awaiting_approval: "sev-medium",
  approved: "sev-low",
  rejected: "sev-high",
  proposed: "sev-low",
};

export default function DecisionsPage({ onResolved }: { onResolved?: () => void }) {
  const [decisions, setDecisions] = useState<Decision[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const load = useCallback(() => {
    getDecisions().then(setDecisions).catch(() => setDecisions([]));
  }, []);

  useEffect(() => {
    load();
    const id = setInterval(load, POLL.decisions);
    return () => clearInterval(id);
  }, [load]);

  const resolve = async (id: string, approved: boolean) => {
    setBusy(id);
    try {
      await resolveDecision(id, approved);
      load();
      onResolved?.();
    } finally {
      setBusy(null);
    }
  };

  if (!decisions) return <Loader message="Loading decisions..." />;
  if (decisions.length === 0)
    return (
      <div className="empty">
        No decisions yet.
        <br />
        The Studio Director proposes a decision when a change needs human sign-off.
      </div>
    );

  return (
    <div className="grid" style={{ gap: 14, maxWidth: 880 }}>
      {decisions.map((d) => {
        const pending = d.status === "awaiting_approval";
        return (
          <div
            key={d.id}
            className="panel"
            style={pending ? { borderColor: "rgba(217,130,43,0.45)" } : undefined}
          >
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "start" }}>
              <strong style={{ fontSize: 14 }}>{d.title}</strong>
              <span className={`sev ${STATUS[d.status] ?? "sev-low"}`}>
                {d.status.replace(/_/g, " ")}
              </span>
            </div>

            <p style={{ fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6, margin: "10px 0 0" }}>
              {d.summary}
            </p>

            {d.evidence.length > 0 && (
              <div style={{ marginTop: 12 }}>
                <span className="stat-label">Evidence</span>
                {d.evidence.map((e, i) => (
                  <div key={i} style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 3 }}>
                    · {e}
                  </div>
                ))}
              </div>
            )}

            <div style={{ display: "flex", gap: 18, marginTop: 14, flexWrap: "wrap" }}>
              <div>
                <span className="stat-label">Cost impact</span>
                <div
                  className="mono"
                  style={{
                    fontSize: 15,
                    marginTop: 2,
                    color: d.cost_delta > 0 ? "var(--red-bright)" : "var(--teal)",
                  }}
                >
                  {money(d.cost_delta)}
                </div>
              </div>
              <div>
                <span className="stat-label">Schedule impact</span>
                <div className="mono" style={{ fontSize: 15, marginTop: 2 }}>
                  {d.schedule_delta_days > 0 ? "+" : ""}
                  {d.schedule_delta_days} days
                </div>
              </div>
              {d.agents_consulted.length > 0 && (
                <div>
                  <span className="stat-label">Agents consulted</span>
                  <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 4 }}>
                    {d.agents_consulted.map((a) => a.replace(/_/g, " ")).join(", ")}
                  </div>
                </div>
              )}
            </div>

            {pending && (
              <div style={{ display: "flex", gap: 10, marginTop: 16 }}>
                <button
                  className="btn btn-primary"
                  disabled={busy === d.id}
                  onClick={() => resolve(d.id, true)}
                >
                  Approve
                </button>
                <button className="btn" disabled={busy === d.id} onClick={() => resolve(d.id, false)}>
                  Reject
                </button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

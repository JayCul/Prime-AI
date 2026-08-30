import { useEffect, useState } from "react";
import { Loader } from "../../components/Loader";
import { getRisks } from "../../services/api";
import type { ProductionRisk } from "../../types/domain";

const ORDER: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

export default function RisksPage() {
  const [risks, setRisks] = useState<ProductionRisk[] | null>(null);

  useEffect(() => {
    getRisks().then(setRisks).catch(() => setRisks([]));
  }, []);

  if (!risks) return <Loader message="Loading risks..." />;
  if (risks.length === 0)
    return (
      <div className="empty">
        No risks raised.
        <br />
        Specialists record a risk when they find something that could cost the production
        time or money, and each one carries the mitigation they proposed.
      </div>
    );

  const active = risks.filter((r) => !r.resolved);
  const resolved = risks.filter((r) => r.resolved);
  const sorted = [...active].sort(
    (a, b) => (ORDER[a.severity] ?? 9) - (ORDER[b.severity] ?? 9)
  );

  return (
    <div className="grid" style={{ gap: 14, maxWidth: 880 }}>
      {sorted.map((risk) => (
        <div key={risk.id} className="panel">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              gap: 12,
              alignItems: "center",
            }}
          >
            <strong style={{ fontSize: 14 }}>{risk.title}</strong>
            <span className={`sev sev-${risk.severity}`}>{risk.severity}</span>
          </div>

          <p
            style={{
              fontSize: 12.5,
              color: "var(--text-muted)",
              lineHeight: 1.6,
              margin: "10px 0 0",
            }}
          >
            {risk.description}
          </p>

          {risk.mitigation && (
            <div style={{ marginTop: 12 }}>
              <span className="stat-label">Mitigation</span>
              <p
                style={{
                  fontSize: 12.5,
                  color: "var(--text-muted)",
                  lineHeight: 1.6,
                  margin: "4px 0 0",
                }}
              >
                {risk.mitigation}
              </p>
            </div>
          )}
        </div>
      ))}

      {resolved.length > 0 && (
        <div className="panel">
          <p className="panel-title">Resolved ({resolved.length})</p>
          {resolved.map((risk) => (
            <div
              key={risk.id}
              style={{
                display: "flex",
                justifyContent: "space-between",
                gap: 12,
                alignItems: "center",
                padding: "8px 0",
                borderBottom: "1px solid var(--border-soft)",
              }}
            >
              <span style={{ fontSize: 12.5, color: "var(--text-muted)" }}>{risk.title}</span>
              <span className="sev sev-low">resolved</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

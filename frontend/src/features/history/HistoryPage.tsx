import { useEffect, useState } from "react";
import { Loader } from "../../components/Loader";
import { getRuns } from "../../services/api";
import type { AnalysisRun } from "../../services/api";

const STATUS_STYLE: Record<string, { label: string; cls: string }> = {
  completed: { label: "completed", cls: "sev-low" },
  running: { label: "running", cls: "sev-medium" },
  failed: { label: "failed", cls: "sev-high" },
};

const when = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
};

const duration = (ms: number | null) => (ms === null ? null : `${(ms / 1000).toFixed(1)}s`);

export default function HistoryPage({ refreshKey }: { refreshKey: number }) {
  const [runs, setRuns] = useState<AnalysisRun[] | null>(null);

  useEffect(() => {
    getRuns().then(setRuns).catch(() => setRuns([]));
  }, [refreshKey]);

  if (!runs) return <Loader message="Loading history..." />;
  if (runs.length === 0)
    return (
      <div className="empty">
        No analyses yet.
        <br />
        Start one from <strong>New analysis</strong>.
      </div>
    );

  return (
    <div className="grid" style={{ gap: 12, maxWidth: 900 }}>
      {runs.map((run) => {
        const style = STATUS_STYLE[run.status] ?? { label: run.status, cls: "sev-low" };
        return (
          <div key={run.id} className="panel">
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "start" }}>
              <div style={{ minWidth: 0 }}>
                <strong style={{ fontSize: 13.5 }}>{run.objective_text}</strong>
                <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 3 }}>
                  {when(run.started_at)} · {run.source_label}
                  {duration(run.duration_ms) && ` · ${duration(run.duration_ms)}`}
                </div>
              </div>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexShrink: 0 }}>
                {run.readiness_percent !== null && (
                  <span className="pill" style={{ color: "var(--amber-bright)" }}>
                    {run.readiness_percent}% ready
                  </span>
                )}
                <span className={`sev ${style.cls}`}>{style.label}</span>
              </div>
            </div>

            {run.summary && (
              <p style={{ margin: "10px 0 0", fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6 }}>
                {run.summary}
              </p>
            )}

            {run.error && (
              <div style={{ marginTop: 10, fontSize: 12, color: "var(--red-bright)" }}>
                {run.error}
              </div>
            )}

            {run.blocking_issues.length > 0 && (
              <div style={{ marginTop: 10 }}>
                <span className="stat-label">Blocking issues</span>
                {run.blocking_issues.map((issue, i) => (
                  <div key={i} style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 3 }}>
                    · {issue}
                  </div>
                ))}
              </div>
            )}

            {run.agents_run.length > 0 && (
              <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 10 }}>
                agents: {run.agents_run.join(", ")}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

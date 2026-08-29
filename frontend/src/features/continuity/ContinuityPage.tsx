import { useEffect, useState } from "react";
import { Loader } from "../../components/Loader";
import { getContinuity } from "../../services/api";
import type { ContinuityIssue } from "../../types/domain";

export default function ContinuityPage() {
  const [issues, setIssues] = useState<ContinuityIssue[] | null>(null);

  useEffect(() => {
    getContinuity().then(setIssues).catch(() => setIssues([]));
  }, []);

  if (!issues) return <Loader message="Loading continuity report..." />;
  if (issues.length === 0)
    return <div className="empty">No continuity issues found. The Continuity Agent has not run yet.</div>;

  return (
    <div className="grid" style={{ gap: 14, maxWidth: 900 }}>
      {issues.map((issue) => (
        <div key={issue.id} className="panel">
          <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "start" }}>
            <div>
              <strong style={{ fontSize: 13.5 }}>{issue.title}</strong>
              {issue.scene_number !== null && (
                <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginLeft: 8 }}>
                  SCENE {issue.scene_number}
                </span>
              )}
            </div>
            <span className={`sev sev-${issue.severity}`}>{issue.severity}</span>
          </div>

          <div style={{ marginTop: 12, display: "grid", gap: 8 }}>
            <div>
              <span className="stat-label">Established</span>
              <p style={{ margin: "3px 0 0", fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.55 }}>
                {issue.established}
              </p>
            </div>
            <div>
              <span className="stat-label">Conflict</span>
              <p style={{ margin: "3px 0 0", fontSize: 12.5, color: "var(--red-bright)", lineHeight: 1.55 }}>
                {issue.conflict}
              </p>
            </div>
            {issue.recommendation && (
              <div>
                <span className="stat-label">Recommendation</span>
                <p style={{ margin: "3px 0 0", fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.55 }}>
                  {issue.recommendation}
                </p>
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

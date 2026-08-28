import { useEffect, useState } from "react";

interface ResearchSource {
  title: string;
  url: string;
  excerpt: string;
}
interface Finding {
  id: string;
  query: string;
  summary: string;
  sources: ResearchSource[];
  suitability_score: number | null;
  pros: string[];
  risks: string[];
}

const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8100";

export default function ResearchPage() {
  const [findings, setFindings] = useState<Finding[] | null>(null);
  const [parallelReady, setParallelReady] = useState<boolean | null>(null);

  useEffect(() => {
    fetch(`${BASE}/api/projects/aurora/research`)
      .then((r) => r.json())
      .then(setFindings)
      .catch(() => setFindings([]));
    fetch(`${BASE}/health`)
      .then((r) => r.json())
      .then((h) => setParallelReady(Boolean(h.parallel_configured)))
      .catch(() => setParallelReady(false));
  }, []);

  if (!findings) return <div className="empty">Loading research…</div>;

  return (
    <div className="grid" style={{ gap: 16, maxWidth: 900 }}>
      {parallelReady === false && (
        <div className="panel" style={{ borderColor: "rgba(217,83,79,0.4)" }}>
          <p className="panel-title" style={{ color: "var(--red-bright)" }}>
            External research unavailable
          </p>
          <p style={{ margin: 0, fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6 }}>
            No Parallel API key is configured, so the Research Agent cannot reach the web. It will report
            that it could not check rather than answering from memory, and no findings will be produced.
            Set <span className="mono">PARALLEL_API_KEY</span> in <span className="mono">backend/.env</span>.
          </p>
        </div>
      )}

      {findings.length === 0 ? (
        <div className="empty">
          No research findings yet.
          <br />
          Every finding here is backed by real sources returned by Parallel Search.
        </div>
      ) : (
        findings.map((f) => (
          <div key={f.id} className="panel">
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "start" }}>
              <strong style={{ fontSize: 13.5 }}>{f.query}</strong>
              {f.suitability_score !== null && (
                <span className="pill" style={{ color: "var(--amber-bright)" }}>
                  {f.suitability_score}% suitable
                </span>
              )}
            </div>

            <p style={{ fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6, margin: "10px 0 0" }}>
              {f.summary}
            </p>

            {f.pros.length > 0 && (
              <div style={{ marginTop: 10 }}>
                {f.pros.map((p) => (
                  <div key={p} style={{ fontSize: 12, color: "var(--teal)" }}>+ {p}</div>
                ))}
              </div>
            )}
            {f.risks.length > 0 && (
              <div style={{ marginTop: 6 }}>
                {f.risks.map((r) => (
                  <div key={r} style={{ fontSize: 12, color: "var(--amber-bright)" }}>! {r}</div>
                ))}
              </div>
            )}

            <div style={{ marginTop: 14 }}>
              <span className="stat-label">Sources ({f.sources.length})</span>
              {f.sources.map((s) => (
                <div key={s.url} style={{ marginTop: 6 }}>
                  <a
                    href={s.url}
                    target="_blank"
                    rel="noreferrer"
                    style={{ fontSize: 12, color: "var(--violet)", textDecoration: "none" }}
                  >
                    {s.title}
                  </a>
                  <div className="mono" style={{ fontSize: 10, color: "var(--text-dim)" }}>{s.url}</div>
                </div>
              ))}
            </div>
          </div>
        ))
      )}
    </div>
  );
}

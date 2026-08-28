import { useEffect, useState } from "react";

const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8100";

interface SceneRef {
  number: number;
  heading: string;
  location?: string;
  complexity?: number;
  requirements?: string[];
}
interface ContinuityIssue {
  id: string;
  title: string;
  scene_number: number | null;
  severity: string;
  recommendation: string;
}
interface PostData {
  has_data: boolean;
  has_schedule?: boolean;
  total_scenes?: number;
  scheduled_scenes?: number;
  unscheduled_scenes?: SceneRef[];
  vfx_scenes?: SceneRef[];
  audio_scenes?: SceneRef[];
  unresolved_continuity?: ContinuityIssue[];
  capture_tracking_available?: boolean;
}

function SceneList({ scenes, tone }: { scenes: SceneRef[]; tone?: string }) {
  return (
    <>
      {scenes.map((s) => (
        <div
          key={s.number}
          style={{
            display: "flex",
            justifyContent: "space-between",
            gap: 12,
            padding: "7px 0",
            borderBottom: "1px solid var(--border-soft)",
          }}
        >
          <div style={{ minWidth: 0 }}>
            <span className="mono" style={{ fontSize: 11, color: tone ?? "var(--text-dim)" }}>
              SC {String(s.number).padStart(2, "0")}
            </span>
            <span style={{ fontSize: 12.5, marginLeft: 10 }}>{s.heading}</span>
            {s.requirements && s.requirements.length > 0 && (
              <div style={{ fontSize: 11, color: "var(--text-dim)", marginTop: 2 }}>
                {s.requirements.join(" · ")}
              </div>
            )}
          </div>
          {s.location && (
            <span style={{ fontSize: 11.5, color: "var(--text-dim)", flexShrink: 0 }}>{s.location}</span>
          )}
        </div>
      ))}
    </>
  );
}

export default function PostProductionPage() {
  const [data, setData] = useState<PostData | null>(null);

  useEffect(() => {
    const load = () =>
      fetch(`${BASE}/api/projects/aurora/post-production`)
        .then((r) => r.json())
        .then(setData)
        .catch(() => setData(null));
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);

  if (!data) return <div className="empty">Loading post-production status…</div>;
  if (!data.has_data) return <div className="empty">No scenes yet. Run an analysis first.</div>;

  const unscheduled = data.unscheduled_scenes ?? [];
  const vfx = data.vfx_scenes ?? [];
  const audio = data.audio_scenes ?? [];
  const continuity = data.unresolved_continuity ?? [];
  const coverage = data.total_scenes
    ? Math.round(((data.scheduled_scenes ?? 0) / data.total_scenes) * 100)
    : 0;

  return (
    <div className="grid" style={{ gap: 16, maxWidth: 940 }}>
      <div className="panel">
        <p className="panel-title">Scheduled coverage</p>
        <div className={`stat-value ${coverage < 100 ? "danger" : "ok"}`}>
          {data.scheduled_scenes} / {data.total_scenes}
        </div>
        <div className="stat-sub">scenes with a place in the shooting schedule</div>
        <div className={`meter ${coverage < 100 ? "danger" : "ok"}`}>
          <span style={{ width: `${coverage}%` }} />
        </div>
        <p
          style={{
            margin: "14px 0 0",
            fontSize: 11.5,
            color: "var(--text-dim)",
            lineHeight: 1.6,
            borderTop: "1px solid var(--border-soft)",
            paddingTop: 12,
          }}
        >
          Prime AI plans the shoot, it does not observe one, so there is no footage-capture data to
          report. Everything below is derived from the schedule, the scenes' own requirements and the
          continuity record, rather than from invented filming progress.
        </p>
      </div>

      <div className="panel">
        <p className="panel-title" style={unscheduled.length ? { color: "var(--red-bright)" } : undefined}>
          Missing coverage · {unscheduled.length}
        </p>
        {unscheduled.length === 0 ? (
          <div style={{ fontSize: 12.5, color: "var(--teal)" }}>
            Every scene has a place in the schedule.
          </div>
        ) : (
          <>
            <p style={{ margin: "0 0 10px", fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.55 }}>
              These scenes appear in the screenplay but in no shooting day. After a crisis re-plan,
              dropped scenes surface here immediately.
            </p>
            <SceneList scenes={unscheduled} tone="var(--red-bright)" />
          </>
        )}
      </div>

      <div className="grid grid-2">
        <div className="panel">
          <p className="panel-title">VFX work implied · {vfx.length}</p>
          {vfx.length === 0 ? (
            <div className="empty" style={{ padding: 16 }}>No VFX requirements recorded.</div>
          ) : (
            <SceneList scenes={vfx} tone="var(--violet)" />
          )}
        </div>
        <div className="panel">
          <p className="panel-title">Sound work implied · {audio.length}</p>
          {audio.length === 0 ? (
            <div className="empty" style={{ padding: 16 }}>No sound requirements recorded.</div>
          ) : (
            <SceneList scenes={audio} tone="var(--teal)" />
          )}
        </div>
      </div>

      <div className="panel">
        <p className="panel-title" style={continuity.length ? { color: "var(--red-bright)" } : undefined}>
          Continuity following the film into the edit · {continuity.length}
        </p>
        {continuity.length === 0 ? (
          <div style={{ fontSize: 12.5, color: "var(--teal)" }}>No unresolved continuity issues.</div>
        ) : (
          continuity.map((c) => (
            <div key={c.id} style={{ padding: "9px 0", borderBottom: "1px solid var(--border-soft)" }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 10 }}>
                <span style={{ fontSize: 12.5 }}>
                  {c.scene_number !== null && (
                    <span className="mono" style={{ fontSize: 11, color: "var(--text-dim)", marginRight: 8 }}>
                      SC {c.scene_number}
                    </span>
                  )}
                  {c.title}
                </span>
                <span className={`sev sev-${c.severity}`}>{c.severity}</span>
              </div>
              {c.recommendation && (
                <div style={{ fontSize: 11.5, color: "var(--text-dim)", marginTop: 4 }}>
                  {c.recommendation}
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

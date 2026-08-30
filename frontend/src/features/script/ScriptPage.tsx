import { useEffect, useState } from "react";
import { Loader } from "../../components/Loader";
import { getScenes } from "../../services/api";
import type { Scene } from "../../types/domain";

export default function ScriptPage() {
  const [scenes, setScenes] = useState<Scene[] | null>(null);

  useEffect(() => {
    getScenes().then(setScenes).catch(() => setScenes([]));
  }, []);

  if (!scenes) return <Loader message="Loading screenplay..." />;
  if (scenes.length === 0) return <div className="empty">No scenes found.</div>;

  return (
    <div className="grid grid-2">
      {scenes.map((scene) => (
        <div key={scene.id} className="panel">
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              gap: 10,
            }}
          >
            <div style={{ minWidth: 0 }}>
              <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                SCENE {scene.number}
              </span>
              <div style={{ fontSize: 13.5, fontWeight: 600, marginTop: 3 }}>{scene.heading}</div>
            </div>
            {scene.weather_sensitive && <span className="sev sev-medium">weather</span>}
          </div>

          {scene.synopsis && (
            <p style={{ fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.55, margin: "10px 0 0" }}>
              {scene.synopsis}
            </p>
          )}

          <div style={{ marginTop: 12 }}>
            <span className="stat-label">Production complexity</span>
            <div className={`meter ${scene.complexity > 75 ? "danger" : ""}`}>
              <span style={{ width: `${scene.complexity}%` }} />
            </div>
            <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 4 }}>
              {scene.complexity}/100 · {scene.page_count} pages · {scene.time_of_day}
            </div>
          </div>

          {scene.props.length > 0 && (
            <div style={{ marginTop: 10, display: "flex", gap: 6, flexWrap: "wrap" }}>
              {scene.props.map((p) => (
                <span key={p} className="pill">{p}</span>
              ))}
            </div>
          )}

          {scene.special_requirements.length > 0 && (
            <div style={{ marginTop: 8, display: "flex", gap: 6, flexWrap: "wrap" }}>
              {scene.special_requirements.map((r) => (
                <span key={r} className="pill" style={{ color: "var(--amber-bright)" }}>{r}</span>
              ))}
            </div>
          )}

          {scene.depends_on_scene_numbers.length > 0 && (
            <div className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", marginTop: 10 }}>
              depends on scene {scene.depends_on_scene_numbers.join(", ")}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

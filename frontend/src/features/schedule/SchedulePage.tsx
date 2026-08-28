import { useEffect, useState } from "react";

const BASE = import.meta.env.VITE_BACKEND_URL || "http://localhost:8100";

interface Day {
  day_number: number;
  shoot_date: string | null;
  location_name: string;
  scene_numbers: number[];
  cast_names: string[];
  estimated_cost: number;
}
interface ScheduleData {
  exists: boolean;
  version?: number;
  versions: number;
  rationale?: string;
  days: Day[];
  total_estimated_cost?: number;
}

const money = (n: number) => `$${Math.round(n).toLocaleString()}`;

export default function SchedulePage() {
  const [data, setData] = useState<ScheduleData | null>(null);

  useEffect(() => {
    const load = () =>
      fetch(`${BASE}/api/projects/aurora/schedule`)
        .then((r) => r.json())
        .then(setData)
        .catch(() => setData(null));
    load();
    const id = setInterval(load, 5000);
    return () => clearInterval(id);
  }, []);

  if (!data) return <div className="empty">Loading schedule…</div>;
  if (!data.exists)
    return (
      <div className="empty">
        No shooting schedule yet.
        <br />
        The Scheduling Agent builds one during an analysis.
      </div>
    );

  return (
    <div className="grid" style={{ gap: 16, maxWidth: 940 }}>
      <div className="panel">
        <p className="panel-title">
          Schedule v{data.version} · {data.days.length} shooting days
          {data.versions > 1 && ` · ${data.versions} versions`}
        </p>
        <div className="stat-value accent">{money(data.total_estimated_cost ?? 0)}</div>
        <div className="stat-sub">estimated across all days</div>
        {data.rationale && (
          <p style={{ fontSize: 12.5, color: "var(--text-muted)", lineHeight: 1.6, marginTop: 12 }}>
            {data.rationale}
          </p>
        )}
      </div>

      <div className="grid" style={{ gap: 10 }}>
        {data.days.map((d) => (
          <div key={d.day_number} className="panel" style={{ padding: 14 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 12, alignItems: "start" }}>
              <div style={{ minWidth: 0 }}>
                <div style={{ display: "flex", alignItems: "baseline", gap: 10 }}>
                  <strong className="mono" style={{ fontSize: 13, color: "var(--amber-bright)" }}>
                    DAY {String(d.day_number).padStart(2, "0")}
                  </strong>
                  <span style={{ fontSize: 13 }}>{d.location_name}</span>
                  {d.shoot_date && (
                    <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)" }}>
                      {d.shoot_date}
                    </span>
                  )}
                </div>
                <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 6 }}>
                  Scenes {d.scene_numbers.join(", ") || "none"}
                </div>
                {d.cast_names.length > 0 && (
                  <div style={{ fontSize: 11.5, color: "var(--text-dim)", marginTop: 3 }}>
                    Cast: {d.cast_names.join(", ")}
                  </div>
                )}
              </div>
              <strong className="mono" style={{ fontSize: 13, flexShrink: 0 }}>
                {money(d.estimated_cost)}
              </strong>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

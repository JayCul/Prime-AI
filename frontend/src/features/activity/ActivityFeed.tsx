import { useEffect, useRef } from "react";
import type { AgentEvent } from "../../types/domain";

const LABEL: Record<string, string> = {
  studio_director: "Studio Director",
  creative: "Creative",
  production: "Production",
  research: "Research",
  continuity: "Continuity",
  scheduling: "Scheduling",
  finance: "Finance",
};

// Events whose type should read as an alert rather than routine progress.
const ALERT_TYPES = new Set(["CONTINUITY_ALERT_CREATED", "TASK_FAILED", "PRODUCTION_DISRUPTION", "APPROVAL_REQUIRED"]);

const time = (iso: string) => {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "" : d.toISOString().slice(11, 19);
};

export default function ActivityFeed({ events, limit = 200 }: { events: AgentEvent[]; limit?: number }) {
  const endRef = useRef<HTMLDivElement>(null);
  const shown = events.slice(-limit);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [events.length]);

  if (shown.length === 0) {
    return (
      <div className="empty">
        No agent activity yet.
        <br />
        Run <strong>Prepare for production</strong> to put the studio to work.
      </div>
    );
  }

  return (
    <div style={{ overflowY: "auto", flex: 1, minHeight: 0, paddingRight: 4 }}>
      {shown.map((event) => (
        <div
          key={event.id}
          style={{
            display: "grid",
            gridTemplateColumns: "58px 1fr",
            gap: 10,
            padding: "7px 0",
            borderBottom: "1px solid var(--border-soft)",
          }}
        >
          <span className="mono" style={{ fontSize: 10.5, color: "var(--text-dim)", paddingTop: 2 }}>
            {time(event.created_at)}
          </span>
          <div style={{ minWidth: 0 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
              {event.actor && (
                <span
                  style={{
                    fontSize: 10.5,
                    fontWeight: 600,
                    letterSpacing: "0.05em",
                    textTransform: "uppercase",
                    color: ALERT_TYPES.has(event.type) ? "var(--red-bright)" : "var(--amber-bright)",
                  }}
                >
                  {LABEL[event.actor] ?? event.actor}
                </span>
              )}
              {event.tool_name && (
                <span className="mono" style={{ fontSize: 10, color: "var(--text-dim)" }}>
                  {event.tool_name}
                </span>
              )}
            </div>
            {/* Capped, but at the wider of the two measures: the feed is
                scanned for the one entry you want rather than read start
                to finish, and 88ch left most of a full-width dock empty.
                Uncapped is still wrong - across a 1440px screen an
                agent's paragraph ran to roughly 180 characters a line. */}
            <div
              style={{
                fontSize: 12.5,
                color: "var(--text-muted)",
                lineHeight: 1.5,
                marginTop: 2,
                maxWidth: "var(--measure-wide)",
              }}
            >
              {event.message}
            </div>
          </div>
        </div>
      ))}
      <div ref={endRef} />
    </div>
  );
}

import type { AgentEvent } from "../../types/domain";
import ActivityFeed from "./ActivityFeed";

export default function ActivityPage({ events }: { events: AgentEvent[] }) {
  return (
    <div className="panel" style={{ maxHeight: "calc(100vh - 150px)", display: "flex", flexDirection: "column" }}>
      <p className="panel-title">Event timeline · {events.length} events</p>
      <ActivityFeed events={events} />
    </div>
  );
}

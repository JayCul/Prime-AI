import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useEffect, useState } from "react";
import { getOverview, getStatus, submitObjective } from "./services/api";
import type { ProjectOverview } from "./types/domain";
import { useAgentStream } from "./hooks/useAgentStream";
import OverviewPage from "./features/overview/OverviewPage";
import AgentsPage from "./features/agents/AgentsPage";
import ScriptPage from "./features/script/ScriptPage";
import ActivityPage from "./features/activity/ActivityPage";
import ContinuityPage from "./features/continuity/ContinuityPage";
import BudgetPage from "./features/budget/BudgetPage";
import ResearchPage from "./features/research/ResearchPage";

const NAV = [
  { to: "/overview", label: "Overview" },
  { to: "/agents", label: "Agents" },
  { to: "/script", label: "Script" },
  { to: "/budget", label: "Budget" },
  { to: "/research", label: "Research" },
  { to: "/continuity", label: "Continuity" },
  { to: "/activity", label: "Activity" },
];

const TITLES: Record<string, string> = {
  "/overview": "Studio Command Center",
  "/agents": "Agent Network",
  "/script": "Script Intelligence",
  "/budget": "Budget",
  "/research": "Research",
  "/continuity": "Continuity",
  "/activity": "Activity",
};

export default function App() {
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [running, setRunning] = useState(false);
  const { events, agents, refreshAgents } = useAgentStream();
  const location = useLocation();

  const refresh = async () => {
    try {
      setOverview(await getOverview());
    } catch {
      /* the panel shows its own empty state */
    }
  };

  useEffect(() => {
    refresh();
    refreshAgents();
  }, []);

  // While an objective runs, agents are actively mutating project state,
  // so poll the derived views. Idle polling would be wasted work.
  useEffect(() => {
    const id = setInterval(async () => {
      try {
        const status = await getStatus();
        setRunning(status.objective_running);
        if (status.objective_running) {
          refresh();
          refreshAgents();
        }
      } catch {
        /* ignore transient */
      }
    }, 2500);
    return () => clearInterval(id);
  }, []);

  // One final refresh on the running -> idle edge, so the last agent
  // writes are reflected without waiting for the next poll.
  useEffect(() => {
    if (!running) {
      refresh();
      refreshAgents();
    }
  }, [running]);

  const onRun = async () => {
    await submitObjective("Prepare Project Aurora for production.");
    setRunning(true);
  };

  const openIssues = overview?.counts.open_continuity_issues ?? 0;

  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 28 28">
            <circle className="ring" cx="14" cy="14" r="12" />
            <circle className="dot" cx="14" cy="14" r="5" />
          </svg>
          <div>
            <span className="brand-title">Prime AI</span>
            <span className="brand-sub">Film Production OS</span>
          </div>
        </div>

        <nav className="nav">
          <div className="nav-section">Production</div>
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
            >
              <span>{item.label}</span>
              {item.to === "/continuity" && openIssues > 0 && (
                <span className="nav-badge alert">{openIssues}</span>
              )}
              {item.to === "/activity" && events.length > 0 && (
                <span className="nav-badge">{events.length}</span>
              )}
            </NavLink>
          ))}
        </nav>
      </aside>

      <div className="main">
        <header className="topbar">
          <div>
            <h1>{TITLES[location.pathname] ?? "Prime AI"}</h1>
            <div className="crumb">
              {overview?.project.codename ?? "Loading project"}
              {overview ? ` · ${overview.project.genre}` : ""}
            </div>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
            <span className={`pill ${running ? "working" : "online"}`}>
              <span className="dot" />
              {running ? "Agents working" : "Idle"}
            </span>
            <button className="btn btn-primary" onClick={onRun} disabled={running}>
              {running ? "Running…" : "Prepare for production"}
            </button>
          </div>
        </header>

        <main className="page">
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            <Route path="/overview" element={<OverviewPage overview={overview} events={events} />} />
            <Route path="/agents" element={<AgentsPage agents={agents} events={events} />} />
            <Route path="/script" element={<ScriptPage />} />
            <Route path="/budget" element={<BudgetPage overview={overview} />} />
            <Route path="/research" element={<ResearchPage />} />
            <Route path="/continuity" element={<ContinuityPage />} />
            <Route path="/activity" element={<ActivityPage events={events} />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

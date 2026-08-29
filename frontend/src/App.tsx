import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useEffect, useState } from "react";
import { POLL, cancelObjective, getOverview, getStatus } from "./services/api";
import type { ProjectOverview } from "./types/domain";
import { useAgentStream } from "./hooks/useAgentStream";
import { useTheme } from "./hooks/useTheme";
import { PageProgress } from "./components/Loader";
import OverviewPage from "./features/overview/OverviewPage";
import AgentsPage from "./features/agents/AgentsPage";
import ScriptPage from "./features/script/ScriptPage";
import ActivityPage from "./features/activity/ActivityPage";
import ContinuityPage from "./features/continuity/ContinuityPage";
import BudgetPage from "./features/budget/BudgetPage";
import ResearchPage from "./features/research/ResearchPage";
import NewAnalysisPage from "./features/newanalysis/NewAnalysisPage";
import HistoryPage from "./features/history/HistoryPage";
import DecisionsPage from "./features/decisions/DecisionsPage";
import SchedulePage from "./features/schedule/SchedulePage";
import PostProductionPage from "./features/post/PostProductionPage";
import CrisisPanel from "./features/crisis/CrisisPanel";

const NAV = [
  { to: "/new", label: "New analysis" },
  { to: "/overview", label: "Overview" },
  { to: "/agents", label: "Agents" },
  { to: "/script", label: "Script" },
  { to: "/schedule", label: "Schedule" },
  { to: "/budget", label: "Budget" },
  { to: "/research", label: "Research" },
  { to: "/continuity", label: "Continuity" },
  { to: "/post", label: "Post-Production" },
  { to: "/decisions", label: "Decisions" },
  { to: "/crisis", label: "Crisis" },
  { to: "/activity", label: "Activity" },
  { to: "/history", label: "History" },
];

const TITLES: Record<string, string> = {
  "/new": "New Analysis",
  "/overview": "Studio Command Center",
  "/agents": "Agent Network",
  "/script": "Script Intelligence",
  "/schedule": "Shooting Schedule",
  "/budget": "Budget",
  "/research": "Research",
  "/continuity": "Continuity",
  "/post": "Post-Production",
  "/decisions": "Decisions",
  "/crisis": "Crisis Simulation",
  "/activity": "Activity",
  "/history": "Analysis History",
};

export default function App() {
  const [overview, setOverview] = useState<ProjectOverview | null>(null);
  const [running, setRunning] = useState(false);
  const [historyKey, setHistoryKey] = useState(0);
  // Null until the first successful poll. If the backend is unreachable we
  // must NOT keep showing "running" - that was the old bug: a failed poll
  // was swallowed and the UI span forever.
  const [backendUp, setBackendUp] = useState<boolean | null>(null);
  const { events, agents, refreshAgents } = useAgentStream();
  const { theme, toggle: toggleTheme } = useTheme();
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
        setBackendUp(true);
        setRunning((wasRunning) => {
          if (wasRunning && !status.objective_running) setHistoryKey((k) => k + 1);
          return status.objective_running;
        });
        if (status.objective_running) {
          refresh();
          refreshAgents();
        }
      } catch {
        // Surface it instead of leaving a spinner up forever.
        setBackendUp(false);
      }
    }, POLL.status);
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

  const onCancel = async () => {
    try {
      await cancelObjective();
    } catch {
      /* the poll will correct the state regardless */
    }
    setRunning(false);
    setHistoryKey((k) => k + 1);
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
            <button
              className="theme-toggle"
              onClick={toggleTheme}
              title={theme === "light" ? "Switch to dark" : "Switch to light"}
              aria-label={theme === "light" ? "Switch to dark theme" : "Switch to light theme"}
            >
              {theme === "light" ? (
                // Moon: click to go dark.
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
                </svg>
              ) : (
                // Sun: click to go light.
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
                </svg>
              )}
            </button>
            {backendUp === false && (
              <span className="pill failed">
                <span className="dot" />
                Backend unreachable
              </span>
            )}
            <span className={`pill ${running ? "working" : "online"}`}>
              <span className="dot" />
              {running ? "Agents working" : "Idle"}
            </span>
            {running ? (
              <button className="btn" onClick={onCancel}>
                Cancel run
              </button>
            ) : (
              <NavLink to="/new" className="btn btn-primary" style={{ textDecoration: "none" }}>
                New analysis
              </NavLink>
            )}
          </div>
        </header>

        <main className="page">
          {/* Scoped to the content area: the sidebar and the Cancel button
              in the topbar stay usable while a run is in flight. */}
          {running && <PageProgress label="Agents are working. Results appear as each one reports back." />}
          <Routes>
            <Route path="/" element={<Navigate to="/overview" replace />} />
            <Route
              path="/new"
              element={
                <NewAnalysisPage
                  running={running}
                  onStarted={() => {
                    setRunning(true);
                    setHistoryKey((k) => k + 1);
                  }}
                />
              }
            />
            <Route path="/history" element={<HistoryPage refreshKey={historyKey} />} />
            <Route
              path="/decisions"
              element={<DecisionsPage onResolved={() => setHistoryKey((k) => k + 1)} />}
            />
            <Route
              path="/crisis"
              element={
                <CrisisPanel
                  running={running}
                  onStarted={() => {
                    setRunning(true);
                    setHistoryKey((k) => k + 1);
                  }}
                />
              }
            />
            <Route path="/overview" element={<OverviewPage overview={overview} events={events} />} />
            <Route path="/agents" element={<AgentsPage agents={agents} events={events} />} />
            <Route path="/script" element={<ScriptPage />} />
            <Route path="/schedule" element={<SchedulePage />} />
            <Route path="/budget" element={<BudgetPage overview={overview} />} />
            <Route path="/research" element={<ResearchPage />} />
            <Route path="/continuity" element={<ContinuityPage />} />
            <Route path="/post" element={<PostProductionPage />} />
            <Route path="/activity" element={<ActivityPage events={events} />} />
          </Routes>
        </main>
      </div>
    </div>
  );
}

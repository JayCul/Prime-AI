import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { POLL, cancelObjective, getOverview, getStatus } from "./services/api";
import type { ProjectOverview } from "./types/domain";
import { useAgentStream } from "./hooks/useAgentStream";
import { useTheme } from "./hooks/useTheme";
import { PageProgress } from "./components/Loader";
import { useUnseenSections } from "./hooks/useUnseenSections";
import { ProjectSwitcher } from "./components/ProjectSwitcher";
import { NavIcon } from "./components/NavIcon";
import { StatusPills } from "./components/StatusPills";
import RisksPage from "./features/risks/RisksPage";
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

// `alert` marks a count that means something needs attention rather than
// simply existing, so it is coloured as a warning instead of neutral.
const NAV: { to: string; label: string; alert?: boolean }[] = [
  { to: "/new", label: "New analysis" },
  { to: "/overview", label: "Overview" },
  { to: "/agents", label: "Agents" },
  { to: "/script", label: "Script" },
  { to: "/schedule", label: "Schedule" },
  { to: "/budget", label: "Budget" },
  { to: "/research", label: "Research" },
  { to: "/continuity", label: "Continuity", alert: true },
  { to: "/risks", label: "Risks", alert: true },
  { to: "/post", label: "Post-Production" },
  { to: "/decisions", label: "Decisions", alert: true },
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
  "/risks": "Production Risks",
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
  // Three states, not two. A free Render instance sleeps after ~15
  // minutes and takes about 50s to wake, during which every poll fails.
  // Reporting that as "Backend unreachable" tells someone opening the
  // link for the first time that the app is broken, when it is starting.
  const [backendUp, setBackendUp] = useState<boolean | null>(null);
  const [failedPolls, setFailedPolls] = useState(0);
  // A ref, not the state value: the poll interval is created once with an
  // empty dependency list, so it closes over the FIRST render's state and
  // would never observe a later change.
  const backendWasDown = useRef(false);
  const [lastRunId, setLastRunId] = useState<string | null>(null);
  const { events, agents, refreshAgents, resetEvents } = useAgentStream();
  const { theme, toggle: toggleTheme } = useTheme();
  const location = useLocation();
  const { isUnseen } = useUnseenSections(lastRunId, location.pathname);

  // Desktop: a narrow icon rail. Mobile: an overlay drawer. Two states
  // rather than one because they are genuinely different behaviours, and
  // conflating them made the drawer open collapsed.
  const [railCollapsed, setRailCollapsed] = useState(() => {
    try {
      return localStorage.getItem("prime-ai.rail-collapsed") === "1";
    } catch {
      return false;
    }
  });
  const [drawerOpen, setDrawerOpen] = useState(false);
  const isFirstRender = useRef(true);

  const toggleRail = () => {
    setRailCollapsed((v) => {
      try {
        localStorage.setItem("prime-ai.rail-collapsed", v ? "0" : "1");
      } catch {
        /* a remembered preference is a convenience, not a requirement */
      }
      return !v;
    });
  };

  // Navigating from the drawer should close it, or the destination is
  // hidden behind the thing you used to get there.
  useEffect(() => {
    if (isFirstRender.current) {
      isFirstRender.current = false;
      return;
    }
    setDrawerOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!drawerOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawerOpen(false);
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [drawerOpen]);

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

        // Recovering from an outage has to refetch the page's data, not
        // just flip the badge. The overview is otherwise loaded once on
        // mount and then only while an objective runs, so a visitor who
        // arrived while the backend was asleep sat on "Loading project..."
        // for ever, even after it woke - which is precisely what someone
        // opening the link for the first time would experience.
        if (backendWasDown.current) {
          backendWasDown.current = false;
          refresh();
          refreshAgents();
          setHistoryKey((k) => k + 1);
        }
        setBackendUp(true);
        setFailedPolls(0);
        setLastRunId(status.last_completed_run_id);
        setRunning((wasRunning) => {
          if (wasRunning && !status.objective_running) setHistoryKey((k) => k + 1);
          return status.objective_running;
        });
        if (status.objective_running) {
          refresh();
          refreshAgents();
        }
      } catch {
        // Surface it instead of leaving a spinner up forever, but count
        // the failures so a cold start reads as waking rather than dead.
        backendWasDown.current = true;
        setBackendUp(false);
        setFailedPolls((n) => n + 1);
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

  // Everything on screen belongs to the old film, so pull the new one
  // before the next render settles. Shared by the project switcher and by
  // New Analysis, because uploading or removing a screenplay changes the
  // active project just as much as picking one from the menu does.
  const reloadForNewProject = () => {
    setOverview(null);
    refresh();
    refreshAgents();
    resetEvents();
    setHistoryKey((k) => k + 1);
  };

  const onCancel = async () => {
    try {
      await cancelObjective();
    } catch {
      /* the poll will correct the state regardless */
    }
    setRunning(false);
    setHistoryKey((k) => k + 1);
  };

  // ~50s of cold start at a 2.5s poll is 20 attempts; allow 32 before
  // calling it genuinely unreachable.
  const waking = backendUp === false && failedPolls <= 32;

  // Activity is the one count the shell already holds locally, from the
  // live event stream, so it does not come from the server's nav_counts.
  const navCount = (path: string): number =>
    path === "/activity" ? events.length : overview?.nav_counts?.[path] ?? 0;

  return (
    <div
      className={`app${railCollapsed ? " rail-collapsed" : ""}${
        drawerOpen ? " drawer-open" : ""
      }`}
    >
      {drawerOpen && (
        <button className="scrim" aria-label="Close navigation" onClick={() => setDrawerOpen(false)} />
      )}

      <aside className="sidebar">
        <div className="brand">
          <svg className="brand-mark" viewBox="0 0 28 28">
            <circle className="ring" cx="14" cy="14" r="12" />
            <circle className="dot" cx="14" cy="14" r="5" />
          </svg>
          <div className="brand-text">
            <span className="brand-title">Prime AI</span>
            <span className="brand-sub">Orchestrator and specialists</span>
          </div>
        </div>

        <nav className="nav">
          <div className="nav-section">Production</div>
          {NAV.map((item) => {
            const count = navCount(item.to);
            // "new" replaces the number rather than crowding beside it:
            // an unvisited section's headline is that it changed, and the
            // count is still one click away.
            const isNew = count > 0 && isUnseen(item.to);
            return (
              <NavLink
                key={item.to}
                to={item.to}
                title={item.label}
                className={({ isActive }) => `nav-link${isActive ? " active" : ""}`}
              >
                <NavIcon to={item.to} />
                <span className="nav-label">{item.label}</span>
                <span className="nav-meta">
                  {isNew && <span className="nav-new">new</span>}
                  {count > 0 && (
                    <span className={`nav-badge${item.alert ? " alert" : ""}`}>{count}</span>
                  )}
                </span>
              </NavLink>
            );
          })}
        </nav>

        {/* Mobile only: the counterpart to .topbar-status. Sits below the
            nav so it reads as the studio's current state rather than
            another destination. */}
        <div className="rail-status">
          <StatusPills running={running} backendUp={backendUp} waking={waking} />
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <button
            className="icon-btn menu-btn"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open navigation"
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <path d="M4 7h16M4 12h16M4 17h16" />
            </svg>
          </button>

          <button
            className="icon-btn rail-toggle"
            onClick={toggleRail}
            aria-label={railCollapsed ? "Expand navigation" : "Collapse navigation"}
            title={railCollapsed ? "Expand navigation" : "Collapse navigation"}
          >
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <rect x="3" y="4" width="18" height="16" rx="2" />
              <path d="M9 4v16M14.5 9.5L12 12l2.5 2.5" />
            </svg>
          </button>

          <div className="topbar-titles">
            <h1>{TITLES[location.pathname] ?? "Prime AI"}</h1>
            <ProjectSwitcher
              label={
                overview
                  ? `${overview.project.codename}${
                      overview.project.genre ? ` · ${overview.project.genre}` : ""
                    }`
                  : "Loading project"
              }
              running={running}
              onSwitched={reloadForNewProject}
            />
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
            {/* Desktop only. On mobile these move into the drawer, where
                there is room for the words that make them mean
                something. */}
            <span className="topbar-status">
              <StatusPills running={running} backendUp={backendUp} waking={waking} />
            </span>
            {/* On a phone these collapse to their icon: the words cost
                more width than the header can spare, and both actions
                are unambiguous as a glyph. The label stays in the
                accessible name so the control is still announced. */}
            {running ? (
              <button className="btn btn-compact" onClick={onCancel} aria-label="Cancel run">
                <svg
                  className="btn-glyph"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.2"
                  strokeLinecap="round"
                  aria-hidden="true"
                >
                  <path d="M7 7l10 10M17 7L7 17" />
                </svg>
                <span className="btn-label">Cancel run</span>
              </button>
            ) : (
              <NavLink
                to="/new"
                className="btn btn-primary btn-compact"
                style={{ textDecoration: "none" }}
                aria-label="New analysis"
              >
                <svg
                  className="btn-glyph"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.4"
                  strokeLinecap="round"
                  aria-hidden="true"
                >
                  <path d="M12 5.5v13M5.5 12h13" />
                </svg>
                <span className="btn-label">New analysis</span>
              </NavLink>
            )}
          </div>
        </header>

        <main className="page">
          {/* Scoped to the content area: the sidebar and the Cancel button
              in the topbar stay usable while a run is in flight. */}
          {running && <PageProgress label="Agents are working. Results appear as each one reports back." />}

          {/* Without this the whole page sits on "Loading..." with no
              explanation, and the honest reason - a Cloud Run instance is
              cold starting - is invisible. */}
          {waking && (
            <div className="waking-note" role="status">
              <span className="spinner" />
              <span>
                <strong>Waking the Google Cloud Run instance.</strong> The backend scales
                to zero when idle and takes up to a minute to start. Nothing is broken;
                this page will fill in by itself.
              </span>
            </div>
          )}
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
                  onProjectChanged={reloadForNewProject}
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
            <Route path="/risks" element={<RisksPage />} />
            <Route path="/post" element={<PostProductionPage />} />
            <Route path="/activity" element={<ActivityPage events={events} />} />
          </Routes>
        </main>

        {/* Outside <main> so it is pinned to the bottom of the shell and
            stays put while the page scrolls, rather than being something
            you have to reach the end of the content to find. */}
        <footer className="app-footer">
          <span>Designed, engineered, and shipped solo by Justin</span>
          <span className="app-footer-sep" aria-hidden="true" />
          <span className="app-footer-dim">Agentic Cinema 2026</span>
        </footer>
      </div>
    </div>
  );
}

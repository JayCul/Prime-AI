import { useCallback, useEffect, useRef, useState } from "react";
import { activateProject, getProjects } from "../services/api";
import type { ProjectSummary } from "../services/api";

/**
 * The crumb under the page title, upgraded into a project picker.
 *
 * Each uploaded screenplay is its own film, so once someone has analysed
 * more than one there is something real to switch between. With a single
 * project it stays a plain label rather than an empty menu that implies
 * choices that do not exist.
 */
export function ProjectSwitcher({
  label,
  running,
  onSwitched,
}: {
  label: string;
  running: boolean;
  onSwitched: () => void;
}) {
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const boxRef = useRef<HTMLDivElement | null>(null);

  const load = useCallback(() => {
    getProjects()
      .then((r) => setProjects(r.projects))
      .catch(() => setProjects([]));
  }, []);

  useEffect(() => {
    load();
  }, [load, label]);

  // Close on outside click and on Escape, so the menu never strands the
  // user with no obvious way out.
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const list = projects ?? [];

  // One project is not a choice. Show the crumb exactly as before.
  if (list.length <= 1) return <div className="crumb">{label}</div>;

  const choose = async (project: ProjectSummary) => {
    if (project.is_active) {
      setOpen(false);
      return;
    }
    setBusy(project.id);
    setError(null);
    try {
      await activateProject(project.id);
      setOpen(false);
      onSwitched();
      load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not switch project.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="project-switcher" ref={boxRef}>
      <button
        className={`crumb crumb-button${open ? " open" : ""}`}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        title="Switch project"
      >
        <span>{label}</span>
        <svg viewBox="0 0 16 16" aria-hidden="true">
          <path
            d="M4 6l4 4 4-4"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open && (
        <div className="project-menu" role="listbox">
          <div className="project-menu-head">Projects</div>
          {list.map((project) => (
            <button
              key={project.id}
              role="option"
              aria-selected={project.is_active}
              className={`project-option${project.is_active ? " active" : ""}`}
              disabled={busy !== null || running}
              onClick={() => choose(project)}
            >
              <span className="project-option-main">
                <span className="project-option-name">
                  {project.codename || project.name}
                  {project.is_demo && <span className="project-tag">demo</span>}
                </span>
                <span className="project-option-sub">
                  {project.genre ? `${project.genre} · ` : ""}
                  {project.scenes} scene{project.scenes === 1 ? "" : "s"} ·{" "}
                  {project.analyses} analys{project.analyses === 1 ? "is" : "es"}
                  {!project.screenplay_ingested && !project.is_demo && " · not yet analysed"}
                </span>
              </span>
              {project.is_active && <span className="project-check">in focus</span>}
            </button>
          ))}

          {running && (
            <div className="project-menu-note">
              An analysis is running. Wait for it to finish, or cancel it, before switching.
            </div>
          )}
          {error && <div className="project-menu-note error">{error}</div>}
        </div>
      )}
    </div>
  );
}

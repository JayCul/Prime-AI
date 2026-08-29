/**
 * Loading affordances for the content area.
 *
 * Deliberately never covers the sidebar or topbar: navigation and the
 * Cancel button must stay reachable while a run is in flight, and a
 * modal spinner over the whole app would take both away.
 */

export function Loader({ message = "Loading…" }: { message?: string }) {
  return (
    <div className="loader" role="status" aria-live="polite">
      <div className="spinner" />
      <span>{message}</span>
    </div>
  );
}

/** Indeterminate bar shown while agents are working. Non-blocking: the
 *  data already on screen stays readable underneath. */
export function PageProgress({ label }: { label?: string }) {
  return (
    <>
      <div className="page-progress" role="progressbar" aria-label={label ?? "Working"}>
        <span />
      </div>
      {label && (
        <div className="working-note">
          <span className="spinner sm" />
          {label}
        </div>
      )}
    </>
  );
}

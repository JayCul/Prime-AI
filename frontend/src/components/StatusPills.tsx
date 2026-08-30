/**
 * Run status and backend reachability.
 *
 * Rendered in two places and shown in one at a time: the top bar on
 * desktop, the navigation drawer on mobile. On a phone the header has to
 * hold a menu button, a title, a project switcher, a theme toggle and a
 * primary action, and the status pills were the part that lost. Squeezed
 * to a bare coloured dot, "Idle" and "Backend unreachable" looked
 * identical at a glance, which is the wrong thing to make ambiguous.
 *
 * One component so the two copies cannot drift apart.
 */
export function StatusPills({
  running,
  backendUp,
}: {
  running: boolean;
  backendUp: boolean | null;
}) {
  return (
    <>
      {backendUp === false && (
        <span className="pill failed">
          <span className="dot" />
          <span className="pill-label">Backend unreachable</span>
        </span>
      )}
      <span className={`pill ${running ? "working" : "online"}`}>
        <span className="dot" />
        <span className="pill-label">{running ? "Agents working" : "Idle"}</span>
      </span>
    </>
  );
}

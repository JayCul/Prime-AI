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
  waking = false,
}: {
  running: boolean;
  backendUp: boolean | null;
  /** Polls are failing, but not yet for long enough to mean broken.
   *  The backend is a Google Cloud Run service that scales to zero when
   *  idle and takes about 50 seconds to come back, so the first person to
   *  open the link after a quiet spell sees every request fail. Telling
   *  them the backend is unreachable reads as "this app is broken" when
   *  the true answer is "wait twenty seconds". */
  waking?: boolean;
}) {
  return (
    <>
      {backendUp === false &&
        (waking ? (
          <span className="pill working" title="The Cloud Run instance scales to zero when idle">
            <span className="dot" />
            <span className="pill-label">Waking the Cloud Run instance...</span>
          </span>
        ) : (
          <span className="pill failed">
            <span className="dot" />
            <span className="pill-label">Backend unreachable</span>
          </span>
        ))}
      <span className={`pill ${running ? "working" : "online"}`}>
        <span className="dot" />
        <span className="pill-label">{running ? "Agents working" : "Idle"}</span>
      </span>
    </>
  );
}

/**
 * Icons for the sidebar.
 *
 * Added because the collapsed rail was unusable without them: with the
 * labels hidden it rendered as a 60px column showing nothing but a few
 * badge numbers, so there was no way to tell Budget from Research. Text
 * initials were the cheaper option and a worse one, since half the
 * sections collide on their first letter (Script/Schedule,
 * Research/Risks, Continuity/Crisis, Agents/Activity).
 *
 * Line icons on a 24 box, matching the stroke weight already used by the
 * theme toggle and the chevrons.
 */

const PATHS: Record<string, string> = {
  "/new": "M12 5v14M5 12h14",
  "/overview": "M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z",
  "/agents": "M9 11a3 3 0 100-6 3 3 0 000 6zM3 20a6 6 0 0112 0M17 11a3 3 0 100-6M21 20a6 6 0 00-4-5.7",
  "/script": "M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6",
  "/schedule": "M4 6h16v14H4zM4 10h16M9 3v4M15 3v4",
  "/budget": "M12 3v18M8.5 7.5h5a2.5 2.5 0 010 5h-3a2.5 2.5 0 000 5h5",
  "/research": "M11 18a7 7 0 100-14 7 7 0 000 14zM20 20l-4-4",
  "/continuity": "M9 13a4 4 0 006 .5l2-2a4 4 0 00-6-6l-1 1M14 11a4 4 0 00-6-.5l-2 2a4 4 0 006 6l1-1",
  "/risks": "M12 4l9 16H3zM12 10v4M12 17.5v.5",
  "/post": "M3 5h18v14H3zM7 5v14M17 5v14M3 9.5h4M3 14.5h4M17 9.5h4M17 14.5h4",
  "/decisions": "M4 5h16v14H4zM8.5 12l2.5 2.5 4.5-5",
  "/crisis": "M13 3L5 14h6l-1 7 8-11h-6z",
  "/activity": "M3 12h4l3-8 4 16 3-8h4",
  "/history": "M4 12a8 8 0 108-8 8 8 0 00-6.5 3.4M4 4v4h4M12 8v4.5l3 1.7",
};

export function NavIcon({ to }: { to: string }) {
  const d = PATHS[to];
  if (!d) return null;
  return (
    <svg
      className="nav-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={d} />
    </svg>
  );
}

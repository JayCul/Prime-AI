import { useCallback, useEffect, useState } from "react";

/**
 * Tracks which sidebar sections hold results the user has not looked at
 * since the last analysis finished.
 *
 * Keyed off the run id rather than the counts, because counts also move
 * when a human resolves a decision or clears a screenplay, and those are
 * not "new results" to flag. A run id changes exactly once per completed
 * analysis, which is precisely the event worth marking.
 *
 * Persisted so a page reload does not silently clear every marker: the
 * badges are only useful if they survive until the user actually visits
 * the section.
 */

const KEY = "prime-ai.seen-sections.v1";

type Stored = { runId: string; seen: string[] };

function read(): Stored | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Stored) : null;
  } catch {
    // Private windows and blocked site data both throw. The feature is a
    // convenience, so degrade to "nothing is marked new" rather than
    // breaking the shell.
    return null;
  }
}

function write(value: Stored) {
  try {
    localStorage.setItem(KEY, JSON.stringify(value));
  } catch {
    /* see read() */
  }
}

export function useUnseenSections(lastRunId: string | null, currentPath: string) {
  const [state, setState] = useState<Stored>(() => read() ?? { runId: "", seen: [] });

  // A finished analysis resets the seen set, so every section with new
  // content is flagged again.
  useEffect(() => {
    if (!lastRunId) return;
    setState((prev) => {
      if (prev.runId === lastRunId) return prev;
      const next = { runId: lastRunId, seen: [] as string[] };
      write(next);
      return next;
    });
  }, [lastRunId]);

  // Visiting a section marks it seen.
  useEffect(() => {
    setState((prev) => {
      if (prev.seen.includes(currentPath)) return prev;
      const next = { ...prev, seen: [...prev.seen, currentPath] };
      write(next);
      return next;
    });
  }, [currentPath]);

  const isUnseen = useCallback(
    (path: string) => Boolean(state.runId) && !state.seen.includes(path),
    [state]
  );

  return { isUnseen };
}

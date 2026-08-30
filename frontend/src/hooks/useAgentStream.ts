import { useCallback, useEffect, useRef, useState } from "react";
import { getAgents, getEvents, subscribeToEvents } from "../services/api";
import type { AgentEvent, AgentInfo } from "../types/domain";

const MAX_EVENTS = 400;

/**
 * Live agent activity. Loads persisted history once, then appends from
 * the SSE stream. The backend replays recent events on connect, so
 * de-duplicate by id rather than assuming the stream starts clean.
 */
export function useAgentStream() {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [agents, setAgents] = useState<AgentInfo[]>([]);
  const seen = useRef<Set<string>>(new Set());

  const push = useCallback((incoming: AgentEvent[]) => {
    setEvents((prev) => {
      const fresh = incoming.filter((e) => !seen.current.has(e.id));
      if (fresh.length === 0) return prev;
      fresh.forEach((e) => seen.current.add(e.id));
      return [...prev, ...fresh].slice(-MAX_EVENTS);
    });
  }, []);

  const refreshAgents = useCallback(async () => {
    try {
      setAgents(await getAgents());
    } catch {
      /* leave previous state rather than blanking the panel */
    }
  }, []);

  /**
   * Drops the accumulated timeline and reloads it for whichever film is
   * now in focus.
   *
   * Needed because this hook appends and never forgets, which is right
   * within one project and wrong across a switch: the activity panel kept
   * showing the previous film's events under the new film's name. The
   * `seen` set has to be cleared too, or the refetched events are all
   * discarded as duplicates and the panel stays empty.
   */
  const resetEvents = useCallback(async () => {
    seen.current.clear();
    setEvents([]);
    try {
      const fresh = await getEvents();
      seen.current = new Set(fresh.map((e) => e.id));
      setEvents(fresh.slice(-MAX_EVENTS));
    } catch {
      /* the panel shows its own empty state */
    }
  }, []);

  useEffect(() => {
    getEvents().then(push).catch(() => undefined);
    const unsubscribe = subscribeToEvents((event) => push([event]));
    return unsubscribe;
  }, [push]);

  return { events, agents, refreshAgents, resetEvents };
}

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

  useEffect(() => {
    getEvents().then(push).catch(() => undefined);
    const unsubscribe = subscribeToEvents((event) => push([event]));
    return unsubscribe;
  }, [push]);

  return { events, agents, refreshAgents };
}

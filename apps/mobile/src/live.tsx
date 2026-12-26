// One live stream per signed-in person. One orb per request, one row per sub-agent.
// The socket reconnects when the app comes back to the foreground, and the `ready` snapshot restores the orbs.
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import { type LiveEvent, type Requests, applyEvent, isOver, watchEvents } from "@yeti/api-client";

import { API_URL } from "./config";
import { tick } from "./haptics";
import { useSession } from "./session";

/** "answered": something was chosen on a notice. Core sends no event for that. */
type Listener = (event: LiveEvent | { type: "answered" }) => void;
type Live = { requests: Requests; offline: boolean; pulse: number; on: (listener: Listener) => () => void; changed: () => void };
const LiveContext = createContext<Live>({ requests: {}, offline: false, pulse: 0, on: () => () => {}, changed: () => {} });
const LINGER_MS = 2000; // a finished request stays a moment, as on the web

const CHANGES_APPROVALS = (e: LiveEvent) => e.type === "ready" || e.type === "link.requested" || e.type.startsWith("approval.");

export function LiveProvider({ children, lingerMs = LINGER_MS }: { children: ReactNode; lingerMs?: number }) {
  const { me, authFetch } = useSession();
  const [requests, setRequests] = useState<Requests>({});
  const [pulse, setPulse] = useState(0);
  const [offline, setOffline] = useState(false);
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  const [epoch, setEpoch] = useState(0); // bumped on foreground to open a fresh socket
  const role = me?.role;
  const listeners = useRef(new Set<Listener>());
  // the provider outlives a sign-out, so one person's cards are dropped for the next
  useEffect(() => {
    setRequests({});
    setOffline(false); // a guest opens no stream that would clear it
  }, [me?.role, me?.name]);
  const on = useCallback((listener: Listener) => {
    listeners.current.add(listener);
    return () => void listeners.current.delete(listener);
  }, []);

  const changed = useCallback(() => listeners.current.forEach((listener) => listener({ type: "answered" })), []);

  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => s === "active" && setEpoch((n) => n + 1));
    return () => sub.remove();
  }, []);

  useEffect(() => {
    // A guest has no live stream (core answers 403), so don't keep asking.
    if (!role || role === "guest") return;
    const live = timers.current;
    const stop = watchEvents(
      role,
      (event) => {
        if (event.type === "ready") setOffline(false);
        listeners.current.forEach((listener) => listener(event));
        setRequests((state) => {
          if (event.type === "agent.status" && event.status === "done" && state[event.turn_id]?.agents.some((a) => a.run_id === event.run_id && a.status !== "done")) tick();
          return applyEvent(state, event);
        });
        if (CHANGES_APPROVALS(event)) setPulse((n) => n + 1);
        if (event.type === "request.status" && isOver(event.status)) {
          live.set(
            event.turn_id,
            setTimeout(() => {
              live.delete(event.turn_id);
              setRequests(({ [event.turn_id]: _gone, ...rest }) => rest);
            }, lingerMs),
          );
        }
      },
      { baseUrl: API_URL, fetchImpl: authFetch(), onOffline: () => setOffline(true) },
    );
    return () => {
      stop();
      live.forEach(clearTimeout);
      live.clear();
    };
  }, [role, epoch, lingerMs, authFetch]);

  return <LiveContext.Provider value={{ requests, offline, pulse, on, changed }}>{children}</LiveContext.Provider>;
}

export const useLive = () => useContext(LiveContext);

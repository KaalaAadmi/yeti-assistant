"use client";

import { useEffect, useRef, useState } from "react";
import { type OrbState, ThinkingOrb } from "thinking-orbs";

import { type LiveEvent, type Request, type Requests, type Status, applyEvent, isOver, watchEvents } from "@/api/events";

const ORB: Record<Status, OrbState> = {
  queued: "breathing",
  thinking: "working",
  searching: "searching",
  using_tools: "connecting",
  waiting_approval: "listening",
  writing: "composing",
  done: "solving",
  failed: "breathing",
};

const WORDS: Record<Status, string> = {
  queued: "Waiting its turn",
  thinking: "Thinking",
  searching: "Searching",
  using_tools: "Using tools",
  waiting_approval: "Waiting for your approval",
  writing: "Writing",
  done: "Done",
  failed: "That didn't work",
};

function label(r: Request): string {
  return r.status === "done" && r.outcome === "awaiting_approval" ? WORDS.waiting_approval : WORDS[r.status];
}

/** One orb per running request and one row per sub-agent, updating live. A finished one stays a moment. */
export function Requests({ role, lingerMs = 2000 }: { role: string; lingerMs?: number }) {
  const [requests, setRequests] = useState<Requests>({});
  const timers = useRef<Map<string, ReturnType<typeof setTimeout>>>(new Map());

  useEffect(() => {
    const live = timers.current;
    const stop = watchEvents(role, (event: LiveEvent) => {
      setRequests((state) => applyEvent(state, event));
      if (event.type === "request.status" && isOver(event.status)) {
        live.set(
          event.turn_id,
          setTimeout(() => {
            live.delete(event.turn_id);
            setRequests(({ [event.turn_id]: _gone, ...rest }) => rest);
          }, lingerMs),
        );
      }
    });
    return () => {
      stop();
      live.forEach(clearTimeout);
      live.clear();
    };
  }, [role, lingerMs]);

  const shown = Object.values(requests);
  if (!shown.length) return null;
  return (
    <ul className="requests" aria-label="Requests in progress">
      {shown.map((r) => (
        <li key={r.turn_id} data-testid="request">
          <ThinkingOrb state={ORB[r.status]} size={20} paused={r.status === "failed"} aria-label={label(r)} />
          <span>{label(r)}</span>
          <ul>
            {r.agents
              .filter((a) => a.parent_run_id)
              .map((a) => (
                <li key={a.run_id} data-testid="agent">
                  {a.task} · {WORDS[a.status]}
                  {a.model && <span className="demo"> ({a.model})</span>}
                </li>
              ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

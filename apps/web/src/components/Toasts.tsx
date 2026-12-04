"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import type { Me } from "@/session";

import { CHANGED } from "./Reminders";

type Toast = { key: string; reminder_id: string; kind: "due" | "timer" | "request" | "media"; text: string };

// A reminder that goes off, a timer that finishes, or a request to accept one. Always on screen,
// so it works on any page. Snooze and Done act on the reminder; a timer only needs dismissing.
export function Toasts({ me }: { me: Me }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(
    () =>
      watchEvents(me.role, (e) => {
        const key = crypto.randomUUID();
        if (e.type === "reminder.due") setToasts((t) => [...t, { key, reminder_id: e.reminder_id, kind: "due", text: e.text }]);
        if (e.type === "timer.done") setToasts((t) => [...t, { key, reminder_id: e.reminder_id, kind: "timer", text: e.text }]);
        if (e.type === "media.available") {
          setToasts((t) => [...t, { key, reminder_id: "", kind: "media", text: `${e.title} is ready` }]);
          window.dispatchEvent(new Event("yeti:media"));
        }
        if (e.type === "reminder.requested")
          setToasts((t) => [...t, { key, reminder_id: e.reminder_id, kind: "request", text: `${e.from} asks you to accept a reminder` }]);
      }),
    [me.role],
  );

  async function act(t: Toast, body: { action: "snooze" | "done" | "accept" | "decline" }) {
    const { response } = await api(me.role).PATCH("/v1/reminders/{reminder_id}", { params: { path: { reminder_id: t.reminder_id } }, body });
    if (!response.ok) return setProblem("That didn't work. Open Reminders to try again.");
    setProblem(null);
    window.dispatchEvent(new Event(CHANGED));
    setToasts((all) => all.filter((x) => x.key !== t.key));
  }
  const dismiss = (t: Toast) => setToasts((all) => all.filter((x) => x.key !== t.key));

  if (toasts.length === 0 && !problem) return null;
  return (
    <aside className="toasts" aria-label="Reminders and notices">
      {problem && <p role="alert">{problem}</p>}
      {toasts.map((t) => (
        <div key={t.key} role="status">
          <strong>{{ timer: "Timer done", request: "Reminder request", media: "Media", due: "Reminder" }[t.kind]}</strong> {t.text}{" "}
          {t.kind === "due" && (
            <>
              <button onClick={() => void act(t, { action: "snooze" })}>Snooze</button>
              <button onClick={() => void act(t, { action: "done" })}>Done</button>
            </>
          )}
          {t.kind === "request" && (
            <>
              <button onClick={() => void act(t, { action: "accept" })}>Accept</button>
              <button onClick={() => void act(t, { action: "decline" })}>Decline</button>
            </>
          )}
          {(t.kind === "timer" || t.kind === "media") && <button onClick={() => dismiss(t)}>Dismiss</button>}
        </div>
      ))}
    </aside>
  );
}

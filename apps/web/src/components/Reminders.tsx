"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Reminder = components["schemas"]["ReminderOut"];
const fail = "Something went wrong on the server. Please try again.";
export const CHANGED = "reminders-changed";
const when = (r: Reminder) =>
  r.place ? `when you ${r.event} ${r.place}` : r.due_at ? new Date(r.due_at).toLocaleString() : "";

// Yours, the house's, and the ones that went off while you were away. A missed one stays here
// until you tick it off, so nothing is lost if the web app was closed.
export function Reminders({ me }: { me: Me }) {
  const [rows, setRows] = useState<Reminder[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [at, setAt] = useState("");

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/reminders");
    if (data) setRows(data);
    else setNote(fail);
  }, [me.role]);
  useEffect(() => void load(), [load]);
  useEffect(() => watchEvents(me.role, (e) => e.type.startsWith("reminder.") && void load()), [me.role, load]);
  useEffect(() => {
    window.addEventListener(CHANGED, load); // a toast acted on a reminder: no socket event for that
    return () => window.removeEventListener(CHANGED, load);
  }, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const { data } = await api(me.role).POST("/v1/reminders", { body: { text, when: at || null } });
    setNote(data ? "Set." : "I couldn't set that. Check the time.");
    if (data) {
      setText("");
      setAt("");
    }
    await load();
  }
  async function act(r: Reminder, action: "snooze" | "done") {
    const { response } = await api(me.role).PATCH("/v1/reminders/{reminder_id}", { params: { path: { reminder_id: r.id } }, body: { action } });
    if (!response.ok) setNote(fail);
    await load();
  }
  async function cancel(r: Reminder) {
    const { response } = await api(me.role).DELETE("/v1/reminders/{reminder_id}", { params: { path: { reminder_id: r.id } } });
    if (!response.ok) setNote(fail);
    await load();
  }

  const waiting = (rows ?? []).filter((r) => ["scheduled", "snoozed", "pending_accept"].includes(r.status));
  const missed = (rows ?? []).filter((r) => r.status === "delivered");
  return (
    <section>
      <h1>Reminders</h1>
      {note && <p role="status">{note}</p>}
      <form onSubmit={(e) => void add(e)}>
        <input aria-label="Reminder" value={text} onChange={(e) => setText(e.target.value)} required />
        <input aria-label="When" type="datetime-local" value={at} onChange={(e) => setAt(e.target.value)} required />
        <button type="submit">Add reminder</button>
      </form>
      <h2>Waiting</h2>
      {waiting.length === 0 && <p className="muted">Nothing is waiting.</p>}
      <ul>
        {waiting.map((r) => (
          <li key={r.id}>
            {r.text} <span className="muted">{when(r)}{r.for_house ? ", for the house" : ""}{r.repeats ? ", repeats" : ""}{r.status === "snoozed" ? ", snoozed" : ""}{r.status === "pending_accept" ? ", waiting to be accepted" : ""}</span>{" "}
            <button onClick={() => void cancel(r)} aria-label={`Cancel ${r.text}`}>Cancel</button>
          </li>
        ))}
      </ul>
      <h2>Went off</h2>
      {missed.length === 0 && <p className="muted">Nothing has gone off.</p>}
      <ul>
        {missed.map((r) => (
          <li key={r.id}>
            {r.text} <span className="muted">{r.delivered_at ? new Date(r.delivered_at).toLocaleString() : ""}</span>{" "}
            {r.mine && <button onClick={() => void act(r, "snooze")} aria-label={`Snooze ${r.text}`}>Snooze</button>}
            <button onClick={() => void act(r, "done")} aria-label={`Done ${r.text}`}>Done</button>
          </li>
        ))}
      </ul>
    </section>
  );
}

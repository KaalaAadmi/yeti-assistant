"use client";

import { Bell, CalendarDays, House, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Reminder = components["schemas"]["ReminderOut"];
type Timer = components["schemas"]["TimerOut"];
const fail = "Something went wrong on the server. Please try again.";
export const CHANGED = "reminders-changed";
const time = (iso: string) => new Date(iso).toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit", hour12: false });
const at = (r: Reminder) => {
  if (r.place) return `${(r.event ?? "").replace(/^./, (c) => c.toUpperCase())} · ${r.place}`;
  if (!r.due_at) return "";
  return r.repeats ? `${new Date(r.due_at).toLocaleDateString("en-IE", { weekday: "short" })} ${time(r.due_at)}` : time(r.due_at);
};
const clock = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
};

// Yours, the house's, and the ones that went off while you were away. A missed one stays here
// until you tick it off, so nothing is lost if the web app was closed.
export function Reminders({ me }: { me: Me }) {
  const [rows, setRows] = useState<Reminder[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [when, setWhen] = useState("");
  const [adding, setAdding] = useState(false);
  const [timers, setTimers] = useState<Timer[]>([]);
  const [now, setNow] = useState(() => Date.now());

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/reminders");
    if (data) setRows(data);
    else setNote(fail);
    const t = await api(me.role).GET("/v1/timers");
    if (t.data) setTimers(t.data);
  }, [me.role]);
  useEffect(() => void load(), [load]);
  useEffect(() => watchEvents(me.role, (e) => (e.type.startsWith("reminder.") || e.type === "timer.done") && void load()), [me.role, load]);
  useEffect(() => {
    window.addEventListener(CHANGED, load); // a toast acted on a reminder: no socket event for that
    return () => window.removeEventListener(CHANGED, load);
  }, [load]);

  useEffect(() => {
    if (timers.length === 0) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [timers.length]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const { data } = await api(me.role).POST("/v1/reminders", { body: { text, when: when || null } });
    setNote(data ? "Set." : "I couldn't set that. Check the time.");
    if (data) {
      setText("");
      setWhen("");
      setAdding(false);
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

  async function stop(t: Timer) {
    const { response } = await api(me.role).DELETE("/v1/timers/{timer_id}", { params: { path: { timer_id: t.id } } });
    if (!response.ok) setNote(fail);
    await load();
  }

  const waiting = (rows ?? []).filter((r) => ["scheduled", "snoozed", "pending_accept"].includes(r.status));
  const missed = (rows ?? []).filter((r) => r.status === "delivered");
  const places = waiting.filter((r) => r.place);
  const repeating = waiting.filter((r) => !r.place && r.repeats);
  const today = waiting.filter((r) => !r.place && !r.repeats);
  const group = (title: string, list: Reminder[], Icon: typeof Bell) =>
    list.length > 0 && (
      <>
        <h2 className="caption">{title}</h2>
        {list.map((r) => (
          <div key={r.id} className="row">
            <Icon size={20} />
            <span className="grow">{r.text}</span>
            <span className="mono">{at(r)}</span>
            {r.for_house && <span className="chip">Shared</span>}
            {r.repeats && <span className="chip">Repeats</span>}
            {r.status === "snoozed" && <span className="chip">snoozed</span>}
            {r.status === "pending_accept" && <span className="chip">waiting to be accepted</span>}
            <button className="icon" onClick={() => void cancel(r)} aria-label={`Cancel ${r.text}`}>Cancel</button>
          </div>
        ))}
      </>
    );
  return (
    <section>
      <div className="page-head">
        <h1>Reminders</h1>
        <button className="primary" onClick={() => setAdding(!adding)} aria-expanded={adding}><Plus size={16} /> New reminder</button>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      {adding && (
        <form className="card" onSubmit={(e) => void add(e)}>
          <input aria-label="Reminder" value={text} onChange={(e) => setText(e.target.value)} required />
          <input aria-label="When" type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} required />
          <button type="submit" className="primary">Add reminder</button>
        </form>
      )}
      <div className="split">
        <div className="rows">
          {waiting.length === 0 && <p className="muted">Nothing is waiting.</p>}
          {group("Today", today, Bell)}
          {group("Repeating", repeating, CalendarDays)}
          {group("Places", places, House)}
          <h2 className="caption">Went off</h2>
          {missed.length === 0 && <p className="muted">Nothing has gone off.</p>}
          {missed.map((r) => (
            <div key={r.id} className="row">
              <Bell size={20} />
              <span className="grow">{r.text}</span>
              <span className="mono">{r.delivered_at ? time(r.delivered_at) : ""}</span>
              {r.mine && <button onClick={() => void act(r, "snooze")} aria-label={`Snooze ${r.text}`}>Snooze</button>}
              <button onClick={() => void act(r, "done")} aria-label={`Done ${r.text}`}>Done</button>
            </div>
          ))}
        </div>
        {timers.length > 0 && (
          <div className="card">
            <p className="caption">Timers</p>
            {timers.map((t) => {
              const left = new Date(t.due_at).getTime() - now;
              return (
                <div key={t.id} className="timer">
                  <strong>{t.label}</strong>
                  <p className="big accent clock">{clock(left)}</p>
                  <p className="muted">of {clock(t.seconds * 1000)}</p>
                  <div className="bar" role="progressbar" aria-label={`${t.label} progress`} aria-valuemin={0} aria-valuemax={t.seconds} aria-valuenow={Math.min(t.seconds, Math.max(0, t.seconds - Math.round(left / 1000)))}>
                    <span style={{ width: `${Math.min(100, Math.max(0, (1 - left / (t.seconds * 1000)) * 100))}%` }} />
                  </div>
                  <button onClick={() => void stop(t)} aria-label={`Cancel timer ${t.label}`}>Cancel timer</button>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}

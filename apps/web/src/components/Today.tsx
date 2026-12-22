"use client";

import { Check, CloudSun, Moon, Route, Sparkles, Building2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";
import { useCallMe } from "@/useCallMe";
import { Outfit } from "./Outfit";

type Today = components["schemas"]["TodayOut"];
type Day = { day: string; planned: string | null; actual: string | null };
const fail = "Something went wrong on the server. Please try again.";
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const str = (v: unknown) => (typeof v === "string" && v ? v : null);

// Core types the week as a loose object, so each field is checked as it is read.
const isDay = (v: unknown): v is Day => typeof v === "object" && v !== null && "day" in v && typeof v.day === "string";
function weekOf(w: Today["office_week"]) {
  const days = Array.isArray(w.days) ? w.days.filter(isDay) : [];
  return { done: typeof w.done === "number" ? w.done : 0, target: typeof w.target === "number" ? w.target : 0, days };
}

const hello = (h: number) => (h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening");

// The day on one screen. Reading never makes the brief: the button does, once a day.
export function TodayScreen({ me }: { me: Me }) {
  const callMe = useCallMe(me);
  const [today, setToday] = useState<Today | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [planned, setPlanned] = useState<string | null>(null);

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/today");
    if (data) setToday(data);
    else setNote(fail);
  }, [me.role]);
  useEffect(() => void load(), [load]);
  useEffect(() => watchEvents(me.role, (e) => e.type === "routine.notice" && void load()), [me.role, load]);

  async function brief() {
    const { data } = await api(me.role).POST("/v1/today/brief");
    if (data) setToday(data);
    else setNote(fail);
  }
  async function plan(value: "office" | "home" | "off") {
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const { response } = await api(me.role).PUT("/v1/office-days/{day}", { params: { path: { day: iso(tomorrow) } }, body: { planned: value } });
    if (response.ok) setPlanned(value);
    else setNote(fail);
  }

  const now = new Date();
  if (!today) return <section><h1>Today</h1>{note && <p role="alert">{note}</p>}</section>;
  const week = weekOf(today.office_week);
  const b = today.brief ?? {};
  const text = str(b.text);
  const legs = Array.isArray(b.legs) ? b.legs.filter((l): l is string => typeof l === "string") : [];
  const weather = str(b.weather);
  const late = b.running_late === true;
  return (
    <section>
      <div className="page-head">
        <div>
          <h1>{hello(now.getHours())}, {callMe}</h1>
          <p className="muted">{now.toLocaleDateString("en-IE", { weekday: "long", day: "numeric", month: "long" })}</p>
        </div>
      </div>
      {note && <p role="alert">{note}</p>}
      {today.outfit && <Outfit role={me.role} outfit={today.outfit} />}
      <div className="today-grid">
        <div className="card">
          <p className="caption"><CloudSun size={16} /> Weather</p>
          {weather ? <p className="big">{weather}</p> : <p className="muted">No forecast yet today.</p>}
          {str(b.weather_sub) && <p className="muted">{str(b.weather_sub)}</p>}
        </div>
        <div className="card">
          <p className="caption"><Route size={16} /> Commute</p>
          {today.leave_by ? <p className="big accent">Leave by {today.leave_by}</p> : <p className="muted">No commute today.</p>}
          {legs.map((l) => (
            <p key={l} className="mono">{l}</p>
          ))}
          {late && <span className="chip warn-chip">Running late</span>}
        </div>
        <div className="card">
          <p className="caption"><Building2 size={16} /> Office week</p>
          <p className="big">Office days this week: {week.done} of {week.target}</p>
          <ol className="week" aria-label="Office days">
            {week.days.map((d) => {
              const cls = d.actual === "office" ? "done" : d.day === iso(now) ? "now" : "";
              const label = new Date(`${d.day}T00:00`).toLocaleDateString("en-IE", { weekday: "short" });
              return (
                <li key={d.day} className={cls} aria-label={`${label}${cls === "done" ? ", in the office" : ""}`}>
                  <span className="dot">{cls === "done" && <Check size={16} />}</span>
                  {label.slice(0, 3)}
                </li>
              );
            })}
          </ol>
        </div>
      </div>
      <div className="card">
        <p className="caption"><Sparkles size={16} /> Morning brief</p>
        {text ? <p>{text}</p> : <p className="muted">No brief yet today.</p>}
        {!text && <button onClick={() => void brief()}>Brief me</button>}
      </div>
      <div className="card">
        <p className="caption">Shopping &amp; reminders</p>
        <p>Shopping list: {today.shopping_open} open</p>
        {today.reminders.map((r) => (
          <p key={r}>Reminder: {r}</p>
        ))}
      </div>
      <div className="card pending">
        <p className="caption"><Moon size={16} /> Tomorrow</p>
        <p>Office or home tomorrow?</p>
        <div className="tabs" role="group" aria-label="Tomorrow">
          {(["office", "home", "off"] as const).map((v) => (
            <button key={v} aria-pressed={planned === v} onClick={() => void plan(v)}>{v[0].toUpperCase() + v.slice(1)}</button>
          ))}
        </div>
      </div>
    </section>
  );
}

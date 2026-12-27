"use client";

import { Check, CloudSun, Moon, Route, Sparkles, Building2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import { dublinDay, dublinHour, dublinToday, legLine, weatherLines, type components } from "@yeti/api-client";
import type { Me } from "@/session";
import { useCallMe } from "@/useCallMe";
import { Outfit } from "./Outfit";

import { CHANGED } from "./Reminders";

type Today = components["schemas"]["TodayOut"];
const fail = "Something went wrong on the server. Please try again.";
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
  useEffect(() => {
    window.addEventListener(CHANGED, load); // a toast answered: no socket event for that
    return () => window.removeEventListener(CHANGED, load);
  }, [load]);

  async function brief() {
    const { data } = await api(me.role).POST("/v1/today/brief");
    if (data) setToday(data);
    else setNote(fail);
  }
  async function put(add: number, body: components["schemas"]["OfficeDayIn"]) {
    const { response } = await api(me.role).PUT("/v1/office-days/{day}", { params: { path: { day: dublinDay(add) } }, body });
    if (!response.ok) setNote(fail);
    return response.ok;
  }
  async function plan(value: "office" | "home" | "off") {
    if (await put(1, { planned: value })) setPlanned(value);
  }
  // about today, so the cards are read again
  async function now_is(body: components["schemas"]["OfficeDayIn"]) {
    if (await put(0, body)) await load();
  }

  if (!today) return <section><h1>Today</h1>{note && <p role="alert">{note}</p>}</section>;
  const week = today.office_week;
  const b = today.brief;
  const legs = b?.legs ?? [];
  const weather = b?.weather ? weatherLines(b.weather) : null;
  const late = b?.running_late;
  return (
    <section>
      <div className="page-head">
        <div>
          <h1>{hello(dublinHour())}, {callMe}</h1>
          <p className="muted">{dublinToday()}</p>
        </div>
      </div>
      {note && <p role="alert">{note}</p>}
      {late && (
        <div className="card pending" role="region" aria-label="Running late">
          <p className="caption"><Route size={16} /> You&apos;re running late</p>
          <p>{late.text}</p>
          {b?.fake && <p className="muted">(demo data)</p>}
          {late.next && <p className="mono">Next bus that works: {legLine(late.next)}</p>}
          <p>You&apos;d arrive {late.arrive}</p>
          <div className="tabs">
            {late.choices.map((c) => (
              <button key={c.value} onClick={() => void now_is({ planned: c.value })}>{c.label}</button>
            ))}
          </div>
        </div>
      )}
      {today.outfit && <Outfit role={me.role} outfit={today.outfit} away={me.away} />}
      <div className="today-grid">
        <div className="card">
          <p className="caption"><CloudSun size={16} /> Weather</p>
          {weather ? <p className="big">{weather.now}</p> : <p className="muted">No forecast yet today.</p>}
          {weather && <p className="muted">{weather.day}</p>}
        </div>
        <div className="card">
          <p className="caption"><Route size={16} /> Commute</p>
          {today.leave_by ? <p className="big accent">Leave by {today.leave_by}</p> : <p className="muted">No commute today.</p>}
          {legs.map((l) => (
            <p key={l.mode} className="mono">{legLine(l)}</p>
          ))}
          {legs.length > 0 && b?.fake && <p className="muted">(demo data)</p>}
        </div>
        <div className="card">
          <p className="caption"><Building2 size={16} /> Office week</p>
          <p className="big">Office days this week: {week.done} of {week.target}</p>
          <ol className="week" aria-label="Office days">
            {week.days.map((d) => {
              const cls = d.actual === "office" ? "done" : d.day === dublinDay() ? "now" : "";
              const label = new Date(`${d.day}T00:00`).toLocaleDateString("en-IE", { weekday: "short" });
              return (
                <li key={d.day} className={cls} aria-label={`${label}${cls === "done" ? ", in the office" : ""}`}>
                  <span className="dot">{cls === "done" && <Check size={16} />}</span>
                  {label.slice(0, 3)}
                </li>
              );
            })}
          </ol>
          <button onClick={() => void now_is({ planned: "off", actual: "off" })}>Mark today a day off</button>
        </div>
      </div>
      <div className="card">
        <p className="caption"><Sparkles size={16} /> Morning brief</p>
        {b?.text ? <p>{b.text}</p> : <p className="muted">No brief yet today.</p>}
        {!b?.text && <button onClick={() => void brief()}>Brief me</button>}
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

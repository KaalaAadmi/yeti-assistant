"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Today = components["schemas"]["TodayOut"];
const fail = "Something went wrong on the server. Please try again.";

// The day on one screen. Reading never makes the brief: the button does, once a day.
export function TodayScreen({ me }: { me: Me }) {
  const [today, setToday] = useState<Today | null>(null);
  const [note, setNote] = useState<string | null>(null);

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

  if (!today) return <section><h1>Today</h1>{note && <p role="alert">{note}</p>}</section>;
  const week = today.office_week as { done: number; target: number };
  const text = typeof today.brief?.text === "string" ? today.brief.text : null;
  return (
    <section>
      <h1>Today</h1>
      {note && <p role="alert">{note}</p>}
      {text ? <p>{text}</p> : <p className="muted">No brief yet today.</p>}
      {!text && <button onClick={() => void brief()}>Brief me</button>}
      <ul>
        {today.leave_by && <li>Leave by {today.leave_by}</li>}
        <li>
          Office days this week: {week.done} of {week.target}
        </li>
        <li>Shopping list: {today.shopping_open} open</li>
        {today.reminders.map((r) => (
          <li key={r}>Reminder: {r}</li>
        ))}
      </ul>
    </section>
  );
}

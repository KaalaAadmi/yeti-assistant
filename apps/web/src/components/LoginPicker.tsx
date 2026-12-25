"use client";

import { ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { type Me, setMe } from "@/session";

import { Orb } from "./Orb";
import type { components } from "@yeti/api-client";

type DevUser = components["schemas"]["DevUser"];

export function LoginPicker({ onPick }: { onPick: (me: Me) => void }) {
  const [users, setUsers] = useState<DevUser[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    api()
      .GET("/v1/dev/users")
      .then(({ data, response }) => {
        if (data) setUsers(data);
        else if (response.status === 404) setProblem("Dev login is switched off on this server. Set YETI_DEV_LOGIN=true.");
        else setProblem("Something went wrong on the server. Please try again.");
      })
      .catch(() => setProblem("I can't reach YETI right now. Is core running?"));
  }, []);

  if (problem) return <main className="signin"><p role="alert">{problem}</p></main>;
  if (!users) return <main className="signin"><p className="muted">Loading…</p></main>;
  return (
    <main className="signin">
      <Orb state="idle" size={64} />
      <h1>Who&apos;s talking to YETI?</h1>
      <p className="muted">Development sign-in with fake people. Nothing here is real.</p>
      <ul className="picker">
        {users.map((u) => (
          <li key={u.id}>
            <button
              onClick={() => {
                const me = { role: u.role, name: u.display_name };
                setMe(me);
                // starts the 10-minute window in which a first phone can become active
                void api(u.role).POST("/v1/dev/sign-in").catch(() => {});
                onPick(me);
              }}
            >
              <span className="avatar" aria-hidden="true">{u.display_name.slice(0, 1)}</span>
              <span className="who">
                {u.display_name}
                <span className="muted">({u.role})</span>
              </span>
              <ChevronRight size={18} aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
    </main>
  );
}

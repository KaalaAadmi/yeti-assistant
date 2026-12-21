"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Connection = components["schemas"]["ConnectionOut"];
const BACK: Record<string, string> = {
  connected: "Google Calendar is connected. Tick the calendars YETI may read.",
  cancelled: "Nothing was connected.",
  failed: "That didn't work. The sign-in link may have expired. Try again.",
};

// Your own Google account and calendars. YETI only reads, and only the ticked ones.
export function Calendars({ me }: { me: Me }) {
  const [state, setState] = useState<Connection | null>(null);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    const back = new URLSearchParams(window.location.search).get("google");
    if (back) {
      setNote(BACK[back] ?? null);
      window.history.replaceState(null, "", window.location.pathname);
    }
    void api(me.role)
      .GET("/v1/connect/google")
      .then(({ data }) => setState(data ?? null));
  }, [me.role]);

  async function connect() {
    const { data } = await api(me.role).GET("/v1/connect/google/start");
    if (!data) return setNote("Something went wrong on the server. Please try again.");
    window.location.assign(data.url);
  }

  async function disconnect() {
    const { response } = await api(me.role).DELETE("/v1/connect/google");
    if (!response.ok) return setNote("Google couldn't be reached to disconnect. Nothing was changed. Try again.");
    setState((s) => (s ? { ...s, connected: false, needs_reconnect: false, calendars: [] } : s));
    setNote("Disconnected. You can also check Google's Third-party connections page.");
  }

  async function tick(id: string, ticked: boolean) {
    const ids = (state?.calendars ?? []).filter((c) => (c.id === id ? ticked : c.ticked)).map((c) => c.id);
    const { data } = await api(me.role).PATCH("/v1/connect/google/calendars", { body: { ids } });
    if (!data) return setNote("That didn't save. Please try again.");
    setState((s) => (s ? { ...s, calendars: data } : s));
    setNote(null);
  }

  if (!state?.configured) return null; // not set up on this server: nothing to offer
  return (
    <div className="card settings">
      <h2>Calendars</h2>
      {note && <p role="alert">{note}</p>}
      {state.needs_reconnect && <p role="alert">Google Calendar needs reconnecting.</p>}
      {state.unreachable && <p role="alert">Google can't be reached right now.</p>}
      {state.connected ? (
        <>
          <ul>
            {state.calendars.map((c) => (
              <li key={c.id}>
                <label>
                  <input type="checkbox" checked={c.ticked} onChange={(e) => void tick(c.id, e.target.checked)} /> {c.summary}
                </label>
              </li>
            ))}
          </ul>
          <button type="button" onClick={() => void disconnect()}>Disconnect Google</button>
        </>
      ) : (
        <button type="button" onClick={() => void connect()}>{state.needs_reconnect ? "Reconnect Google" : "Connect Google"}</button>
      )}
    </div>
  );
}

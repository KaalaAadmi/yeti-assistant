"use client";

import { useState } from "react";

import { api } from "@/api/client";

/** Where an invite link lands: no sign-in, and nothing happens until the button. The token is
 * after `#`, so it never reaches a server log. */
export default function Join() {
  const [said, setSaid] = useState<string | null>(null);
  const [joined, setJoined] = useState(false);
  const [busy, setBusy] = useState(false);

  async function join() {
    const token = window.location.hash.slice(1);
    if (!token) return setSaid("Open the whole link you were sent.");
    setBusy(true);
    try {
      const { data, error } = await api().POST("/v1/join", { body: { token } });
      if (data) {
        window.history.replaceState(null, "", "/join");
        setJoined(true);
        return setSaid(`Welcome, ${data.display_name}. You're in as ${data.role}. Signing in arrives with the move to the house server; Arnav will tell you when.`);
      }
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      setSaid(typeof detail === "string" ? detail : "That didn't work. Try again.");
    } catch {
      setSaid("I can't reach the server.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="signin">
      <h1>Join the house</h1>
      {!joined && <button type="button" className="primary" disabled={busy} onClick={() => void join()}>Join</button>}
      {said && <p role="status">{said}</p>}
    </main>
  );
}

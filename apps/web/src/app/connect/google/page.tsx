"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { session } from "@/api/session";
import { NO_ISSUER, signedIn, startSignIn } from "@/auth";
import { getMe } from "@/session";

const WAITING = "yeti.google";
type Back = { state: string; code: string; to: string };

let read: Back | null = null;

/** Read once, then taken off the address: a code is for one use. */
function arrived(): Back | null {
  const at = new URLSearchParams(window.location.hash.slice(1));
  const state = at.get("state");
  const code = at.get("code");
  if (state && code) {
    window.sessionStorage.setItem(WAITING, JSON.stringify({ state, code, to: at.get("to") === "app" ? "app" : "web" }));
    window.history.replaceState(null, "", "/connect/google");
  }
  const kept = window.sessionStorage.getItem(WAITING);
  if (kept) read = JSON.parse(kept) as Back;
  return read;
}

const sent = new Set<string>(); // a state works once, so it is sent once

/** Google's sign-in comes back here (Q92). Only a signed-in call finishes it, so core can refuse a
 * link that someone else started. */
export default function ConnectGoogle() {
  const [app, setApp] = useState<string | null>(null);
  const [cancelled, setCancelled] = useState<"app" | "web" | null>(null);
  const [done, setDone] = useState(false);
  const [signIn, setSignIn] = useState(false);
  const [said, setSaid] = useState<string | null>(null);

  useEffect(() => {
    const at = new URLSearchParams(window.location.hash.slice(1));
    if (at.get("cancelled")) {
      // nothing to finish: whatever an earlier try left behind goes too
      window.sessionStorage.removeItem(WAITING);
      return setCancelled(at.get("to") === "app" ? "app" : "web");
    }
    const back = arrived();
    if (!back) return setSaid("Open Settings and press Connect again.");
    const { state, code } = back;
    if (back.to === "app") {
      // started on the phone: the app finishes with its own sign-in, never this browser
      window.sessionStorage.removeItem(WAITING);
      return setApp(`yeti://connect-google?${new URLSearchParams({ state, code })}`);
    }
    void (async () => {
      const account = await signedIn().catch(() => false);
      const dev = account ? null : getMe();
      if (!account && !dev) return setSignIn(true);
      if (sent.has(state)) return;
      sent.add(state);
      window.sessionStorage.removeItem(WAITING);
      /** The sign-in ran out on the way: what Google sent is kept for after signing in. */
      const signInAgain = () => {
        window.sessionStorage.setItem(WAITING, JSON.stringify(back));
        sent.delete(state);
        setSignIn(true);
      };
      try {
        const { response, error } = await api(dev?.role).POST("/v1/connect/google/finish", { body: { state, code } });
        if (response.ok) return setDone(true);
        if (account && !session.signedIn()) return signInAgain();
        const detail = (error as { detail?: unknown } | undefined)?.detail;
        setSaid(typeof detail === "string" ? detail : "Google Calendar wasn't connected. Try again.");
      } catch {
        if (account && !session.signedIn()) return signInAgain();
        setSaid("I can't reach YETI right now.");
      }
    })();
  }, []);

  return (
    <main className="signin">
      <h1>Google Calendar</h1>
      {app && (
        <>
          <p className="muted">You started this on your phone.</p>
          <a className="primary" href={app}>Finish in the YETI app</a>
        </>
      )}
      {cancelled && (
        <>
          <p className="muted">Nothing was connected.</p>
          {cancelled === "app" ? (
            <a className="primary" href="yeti://connect-google?cancelled=1">Back to the YETI app</a>
          ) : (
            <a className="primary" href="yeti://">Open the YETI app</a>
          )}
        </>
      )}
      {signIn && (
        <>
          <p className="muted">Sign in to finish connecting your calendar.</p>
          <button type="button" className="primary" onClick={() => void startSignIn({ to: "/connect/google" }).catch(() => setSaid(NO_ISSUER))}>Sign in</button>
        </>
      )}
      {said && <p role="alert">{said}</p>}
      {done && (
        <>
          <p role="status">Google Calendar is connected. Done: open YETI&apos;s Settings (the app, or the web app at home) and tick the calendars YETI may read.</p>
          <a className="primary" href="yeti://">Open the YETI app</a>
        </>
      )}
      {!app && !cancelled && !signIn && !said && !done && <p className="muted">Connecting…</p>}
      {said && <a href="yeti://">Open the YETI app</a>}
    </main>
  );
}

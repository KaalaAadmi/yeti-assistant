"use client";

import type { AuthConfig } from "@yeti/api-client";
import { useEffect, useState } from "react";

import { server, SIGNED_OUT } from "@/api/session";
import { startSignIn } from "@/auth";
import type { Me } from "@/session";

import { LoginPicker } from "./LoginPicker";
import { Orb } from "./Orb";

/** The house account's button. The dev picker joins it only in a development build, and only when
 * core says dev login is on. */
export function SignIn({ note, onPick }: { note: string | null; onPick: (me: Me) => void }) {
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  function load() {
    setProblem(null);
    server.config().then(setConfig, () => setProblem("I can't reach YETI right now. Is core running?"));
  }
  useEffect(load, []);

  const dev = process.env.NODE_ENV !== "production" && config?.dev_login;
  if (dev && !config?.issuer) return <LoginPicker onPick={onPick} />;
  return (
    <>
      <main className="signin">
        <Orb state="idle" size={64} />
        <h1>Sign in to YETI</h1>
        {note && <p role="alert">{note}</p>}
        {problem && <p role="alert">{problem}</p>}
        {problem && <button type="button" onClick={load}>Try again</button>}
        {!config && !problem && <p className="muted">Loading…</p>}
        {config?.issuer && (
          <button type="button" className="primary" onClick={() => void startSignIn().catch(() => setProblem("The sign-in server can't be reached."))}>
            Sign in
          </button>
        )}
        {/* YETI's sign-out leaves the issuer's own session alone (Q94) */}
        {config?.issuer && window.localStorage.getItem(SIGNED_OUT) && <p className="muted">On a shared computer, sign out of Authentik too.</p>}
        {config && !config.issuer && <p className="muted">Sign-in isn&apos;t set up on this server yet.</p>}
      </main>
      {dev && <LoginPicker onPick={onPick} />}
    </>
  );
}

"use client";

import { useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import { server, session } from "@/api/session";
import { signedIn, signOut, startSignIn } from "@/auth";

const INVITE = "yeti.invite";

/** Where an invite link lands: nothing happens until the button. The token is after `#`, so it never
 * reaches a server log. With house accounts, the person signs in first and then joins. */
export default function Join() {
  const [said, setSaid] = useState<string | null>(null);
  const [joined, setJoined] = useState(false);
  const [busy, setBusy] = useState(false);
  const came = useRef(false);
  const invite = useRef(""); // kept until the answer is definite, so Join can be pressed again

  /** `ours`: this page started the sign-in, so an account that can't join is signed out again. */
  async function send(token: string, ours: boolean) {
    setBusy(true);
    invite.current = token;
    const had = await signedIn().catch(() => false);
    try {
      const { data, error, response } = await api().POST("/v1/join", { body: { token } });
      if (data) {
        invite.current = "";
        window.history.replaceState(null, "", "/join");
        setJoined(true);
        return setSaid(`Welcome, ${data.display_name}. You're in as ${data.role}. Done: close this page and open the YETI app.`);
      }
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      setSaid(typeof detail === "string" ? detail : "That didn't work. Try again.");
      if (ours && response.status < 500 && (await signedIn())) await signOut();
    } catch {
      // a refused refresh throws before anything is sent: the invite is kept, and Join signs in
      setSaid(had && !session.signedIn() ? "Signed out. Press Join to sign in again." : "I can't reach the server.");
    } finally {
      setBusy(false);
    }
  }

  // back from signing in: the button was already pressed
  useEffect(() => {
    const token = window.sessionStorage.getItem(INVITE);
    if (!token || came.current) return;
    came.current = true;
    window.sessionStorage.removeItem(INVITE);
    invite.current = token;
    void (async () => {
      if (await signedIn()) await send(token, true);
    })();
  }, []);

  async function join() {
    const token = window.location.hash.slice(1) || invite.current;
    if (!token) return setSaid("Open the whole link you were sent.");
    setBusy(true);
    try {
      const { issuer } = await server.config();
      if (!issuer || (await signedIn())) return await send(token, false);
      window.history.replaceState(null, "", "/join");
      invite.current = token;
      await startSignIn({ to: "/join", invite: token });
    } catch {
      setSaid("I can't reach the server.");
      setBusy(false);
    }
  }

  return (
    <main className="signin">
      <h1>Join the house</h1>
      {!joined && <button type="button" className="primary" disabled={busy} onClick={() => void join()}>Join</button>}
      {said && <p role="status">{said}</p>}
      {joined && <a className="primary" href="yeti://">Open the YETI app</a>}
    </main>
  );
}

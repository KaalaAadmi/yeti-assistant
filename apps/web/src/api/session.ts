// The web's token session. The access token is in memory only; the refresh token is in this tab's
// sessionStorage (Q87), never in localStorage or a cookie.
import { createSession, signInServer } from "@yeti/api-client";

import { CORE_URL } from "./core";

export const SESSION = "yeti.session";
/** Not a secret, and the one thing kept in localStorage: it outlives the tab, so that after a sign-out
 * the next person can't ride on the issuer's own memory of the last one. */
export const SIGNED_OUT = "yeti.signed-out";
export const server = signInServer(CORE_URL);

export type SignedOut = "ended" | "removed" | "unknown";
const listeners = new Set<(why: SignedOut) => void>();
export function onSignedOut(listener: (why: SignedOut) => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}
const tell = (why: SignedOut) => listeners.forEach((l) => l(why));

export const session = createSession({
  store: {
    load: async () => {
      const raw = window.sessionStorage.getItem(SESSION);
      return raw ? JSON.parse(raw) : null;
    },
    save: async (saved) => window.sessionStorage.setItem(SESSION, JSON.stringify(saved)),
    clear: async () => window.sessionStorage.removeItem(SESSION),
  },
  refresh: server.refresh,
  revoke: server.revoke,
  onEnd: () => {
    window.localStorage.setItem(SIGNED_OUT, "1");
    tell("ended");
  },
  onAccount: tell,
});

/** `fetch` that signs requests to core once someone has signed in with an account. */
export const authFetch = session.fetch(CORE_URL);

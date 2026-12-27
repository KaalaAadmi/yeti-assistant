// Who is using this tab, when it is the dev login: the picked role, sent as X-Dev-User. A production
// build has none; sign-in with the house account is auth.ts.
/** `away`: the owner, and core says this request did not come over Tailscale. */
export type Me = { role: string; name: string; away?: boolean };

const KEY = "yeti.dev-user";

export function getMe(): Me | null {
  if (typeof window === "undefined" || process.env.NODE_ENV === "production") return null;
  const raw = window.sessionStorage.getItem(KEY);
  return raw ? (JSON.parse(raw) as Me) : null;
}

export function setMe(me: Me | null) {
  if (me) window.sessionStorage.setItem(KEY, JSON.stringify(me));
  else window.sessionStorage.removeItem(KEY);
}

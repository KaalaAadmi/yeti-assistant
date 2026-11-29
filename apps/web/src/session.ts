// Dev login only: the picked user's role is kept in sessionStorage and sent as X-Dev-User.
// Real sign-in (Authentik OIDC) replaces this file.
export type Me = { role: string; name: string };

const KEY = "yeti.dev-user";

export function getMe(): Me | null {
  const raw = typeof window === "undefined" ? null : window.sessionStorage.getItem(KEY);
  return raw ? (JSON.parse(raw) as Me) : null;
}

export function setMe(me: Me | null) {
  if (me) window.sessionStorage.setItem(KEY, JSON.stringify(me));
  else window.sessionStorage.removeItem(KEY);
}

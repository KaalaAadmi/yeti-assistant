// Core's address. In production the web app and core share one origin (Caddy sends /v1/* to core),
// so no domain is built into the image; the server, which has no origin of its own, leaves it empty.
// NEXT_PUBLIC_YETI_CORE_URL names another place, for a build that isn't behind Caddy.
const own =
  process.env.NODE_ENV !== "production" ? "http://127.0.0.1:8000" : typeof window === "undefined" ? "" : window.location.origin;

export const CORE_URL = process.env.NEXT_PUBLIC_YETI_CORE_URL || own;

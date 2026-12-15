// Core's address. At work http://localhost:8000. At home the Mac's Tailscale name, set in .env.local.
export const API_URL = (process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

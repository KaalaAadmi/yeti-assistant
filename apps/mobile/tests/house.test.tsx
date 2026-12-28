import { fireEvent, screen } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json } from "./fakeCore";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

const held: S["TimetableStatus"] = { mode: "live", checking: false, result: "current", dated: "2026-12-21", version: null, checked_at: "2026-12-22T03:30:00Z" };
let timetable = held;
const row = (name: string, state: string): S["ServiceRow"] => ({ name, state, host: "homelab", connected: state.startsWith("live") });
let asked: string[];

async function open(url: string, role = "owner", name = "Arnav") {
  asked = [];
  timetable = held;
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role, name }));
  const serve = (path: string, body: Parameters<typeof json>[0]) => ({ [`GET ${path}`]: () => (asked.push(path), json(body)) });
  global.fetch = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    ...serve("/v1/services", { connectors: [row("wardrobe", "fake"), row("tfi", "live (read-only)")], found: [{ name: "Mealie", box: "K8 Plus", port: 9925 }], scan_available: true, demo: true } satisfies S["Services"]),
    "POST /v1/system/timetable/refresh": () => ((timetable = { ...held, checking: true }), json(timetable)),
    "GET /v1/system": () => (asked.push("/v1/system"), json({ timetable, checks: [{ name: "Database", up: true }, { name: "Valkey", up: false }], connectors: [row("weather", "off (unreachable)")], backup: { at: "2026-12-22T02:30:00Z", ok: false, step: "vault", ok_at: null } } satisfies S["System"])),
    ...serve("/v1/usage", { month: "2026-12", turns: 12, private_turns: 3, roles: [{ role: "yeti-fast", turns: 9 }], spend_usd: null, budget_usd: null } satisfies S["Usage"]),
  }).impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
}

test("Services lists connections and marks the made-up scan", async () => {
  await open("/services");
  expect(await screen.findByText("Mealie")).toBeTruthy();
  expect(screen.getByText("(demo data)")).toBeTruthy();
  expect(screen.getByText("Connected, read-only")).toBeTruthy();
});

test("Check again says when the reload failed", async () => {
  await open("/services"); // the fake core has no reload route, so the POST is refused
  await screen.findByText("Mealie");
  await fireEvent.press(screen.getByLabelText("Check again"));
  expect(await screen.findByText(/Check again didn’t work/)).toBeTruthy();
});

test("System shows what is down and offers no restart", async () => {
  await open("/system");
  expect(await screen.findByLabelText("Valkey: Down")).toBeTruthy();
  expect(screen.getByLabelText("Database: Up")).toBeTruthy();
  expect(screen.getByLabelText(/^Last backup: Failed at: vault/)).toBeTruthy();
  expect(screen.getByText("Unreachable")).toBeTruthy();
  expect(screen.queryByText(/restart$/i)).toBeNull();
});

test("System shows the timetable's date, and a refresh says Checking until it is done", async () => {
  await open("/system");
  expect(await screen.findByText(/^Published 21 Dec · checked 22 Dec,? 03:30/)).toBeTruthy();
  expect(screen.getByText("Up to date")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Refresh timetable"));
  expect(await screen.findByText("Checking…")).toBeTruthy();
  expect(screen.getByLabelText("Refresh timetable").props.accessibilityState.disabled).toBe(true);
  timetable = { ...held, result: "updated" };
  expect(await screen.findByText("Updated", {}, { timeout: 4000 })).toBeTruthy();
}, 10000);

test("Usage says not available, never zero", async () => {
  await open("/usage");
  expect(await screen.findByText("Not available")).toBeTruthy();
  expect(screen.queryByText(/\$0/)).toBeNull();
  expect(screen.getByLabelText("yeti-fast: 9")).toBeTruthy();
});

test.each(["/services", "/system", "/usage"])("anyone else at %s lands in Chat, and nothing is asked for", async (url) => {
  await open(url, "flatmate", "Marco");
  expect(await screen.findByLabelText("Message")).toBeTruthy();
  expect(screen).toHavePathname("/chat");
  expect(asked).toEqual([]);
});

test("only the owner's More has the three", async () => {
  await open("/more");
  for (const name of ["Services", "System", "Usage"]) expect(await screen.findByLabelText(name)).toBeTruthy();
});

test("a flatmate's More has none of the three", async () => {
  await open("/more", "flatmate", "Marco");
  expect(await screen.findByLabelText("Lists")).toBeTruthy();
  for (const name of ["Services", "System", "Usage"]) expect(screen.queryByLabelText(name)).toBeNull();
});

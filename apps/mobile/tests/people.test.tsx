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

const marco: S["PersonOut"] = { id: "p1", display_name: "Marco", email: null, role: "flatmate", grants: [], version: "v1", discord_linked: false };

async function open() {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  const core = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/people": () => json([marco]),
    "GET /v1/devices": () => json([]),
    "PATCH /v1/people/p1": () => json({ approval_id: "a1" } satisfies S["Asked"]),
    "DELETE /v1/people/p1": () => json({ approval_id: "a2" } satisfies S["Asked"]),
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: "/person-detail?id=p1" });
  jest.useRealTimers();
  return core;
}

it("asks for approval to change a role and keeps showing the old one", async () => {
  await open();
  await fireEvent.press(await screen.findByLabelText("Role: Partner"));
  expect(await screen.findByText("Approve the change to partner in Approvals.")).toBeTruthy();
  expect(screen.getByLabelText("Role: Flatmate").props.accessibilityState.selected).toBe(true);
});

it("asks for approval to remove someone and stays on their page", async () => {
  const core = await open();
  await fireEvent.press(await screen.findByText("Remove Marco from YETI…"));
  await fireEvent.press(screen.getByText("Remove from YETI"));
  expect(await screen.findByText("Approve the removal in Approvals.")).toBeTruthy();
  expect(core.calls.some((c) => c.method === "DELETE")).toBe(true);
});

it("lists who is being removed, and Undo asks for approval", async () => {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  const sam: S["RemovedPerson"] = { id: "p9", display_name: "Sam", role: "flatmate", removed_at: "2026-12-20T10:00:00Z", deletes_at: "2026-12-27T10:00:00Z" };
  const core = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/people": () => json([]),
    "GET /v1/people/removed": () => json([sam]),
    "POST /v1/people/p9/restore": () => json({ approval_id: "a9" } satisfies S["Asked"]),
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: "/people" });
  jest.useRealTimers();
  await fireEvent.press(await screen.findByLabelText("Undo removing Sam"));
  expect(await screen.findByText("Approve undoing Sam's removal in Approvals.")).toBeTruthy();
});

it("says why a stale change was refused, and reloads what core holds", async () => {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  let reads = 0;
  const core = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/people": () => json([reads++ ? { ...marco, role: "partner", version: "v2" } : marco]),
    "GET /v1/devices": () => json([]),
    "PATCH /v1/people/p1": () => json({ detail: "Marco changed since this page was loaded." }, 409),
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: "/person-detail?id=p1" });
  jest.useRealTimers();
  await fireEvent.press(await screen.findByLabelText("Role: Guest"));
  expect(await screen.findByText("Marco changed since this page was loaded.")).toBeTruthy();
  expect(screen.getByLabelText("Role: Partner").props.accessibilityState.selected).toBe(true);
  expect(core.calls.find((c) => c.method === "PATCH")?.body).toEqual({ role: "guest", version: "v1" });
});

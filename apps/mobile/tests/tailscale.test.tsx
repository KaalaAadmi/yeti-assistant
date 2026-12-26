// Arnav away from Tailscale: their screens say so and ask core for nothing that would fail.
import { screen } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json } from "./fakeCore";

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

const original = global.fetch;
afterEach(() => {
  global.fetch = original;
});

async function open(url: string, away: boolean) {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav", away }));
  const fake = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/history": () => json([]),
  });
  global.fetch = fake.impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
  return fake;
}

const SHUT = "Turn on Tailscale to open this";
const YOURS = "Only yours. Turn on Tailscale to see everyone’s.";

test.each([
  ["/people", "/v1/people"],
  ["/person-detail?id=p1", "/v1/people"],
  ["/connectors", "/v1/health/connectors"],
  ["/proposals", "/v1/proposals"],
  ["/wardrobe", "/v1/wardrobe"],
  ["/services", "/v1/services"],
  ["/system", "/v1/system"],
  ["/usage", "/v1/usage"],
])("%s says to turn on Tailscale and asks core for nothing", async (url, path) => {
  const fake = await open(url, true);
  expect(await screen.findByText(SHUT)).toBeTruthy();
  expect(fake.calls.filter((c) => c.path.startsWith(path))).toEqual([]);
});

test("History says it shows only your own", async () => {
  await open("/history", true);
  expect(await screen.findByText(YOURS)).toBeTruthy();
});

test("over Tailscale there is no such line", async () => {
  await open("/history", false);
  await screen.findByText("No history records.");
  expect(screen.queryByText(YOURS)).toBeNull();
});

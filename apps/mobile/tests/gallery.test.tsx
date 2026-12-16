import { screen } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json, USERS } from "./fakeCore";

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0 }),
}));

describe("Development Gallery", () => {
  beforeEach(async () => {
    (SecureStore as unknown as { __store: Map<string, string> }).__store.clear();
    await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  });

  it("renders the design gallery and orb preview in development", async () => {
    const core = fakeCore({
      "GET /v1/dev/users": () => json(USERS),
      "GET /v1/me": () => json({ id: "1", display_name: "Arnav", personality: "composed", role: "owner", discord_linked: false }),
    });
    global.fetch = core.impl;

    await renderRouter("./app", { initialUrl: "/gallery" });
    expect(await screen.findByText("Design Gallery")).toBeTruthy();
    expect(await screen.findByText("ORB PREVIEW (IDLE)")).toBeTruthy();
  });
});

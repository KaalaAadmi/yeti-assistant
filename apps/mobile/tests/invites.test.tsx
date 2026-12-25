import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router } from "expo-router";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";
import { Share } from "react-native";

import { fakeCore, json } from "./fakeCore";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

const invite: S["InviteOut"] = { id: "i1", display_name: "Sam", role: "flatmate", grants: [], expires_at: new Date(Date.now() + 23.5 * 3600_000).toISOString() };
let open_invites: object[];
let held: Promise<void>; // a slow core: the POST answers only when this settles
beforeEach(() => {
  open_invites = [invite];
  held = Promise.resolve();
});
let sent: { method: string; path: string; body: unknown }[];

async function open() {
  sent = [];
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  const record = (method: string, path: string, answer: () => Response) => ({
    [`${method} ${path}`]: async (u: URL, body?: unknown) => {
      sent.push({ method, path: u.pathname, body });
      await held;
      return answer();
    },
  });
  global.fetch = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/people": () => json([]),
    "GET /v1/people/discord-blocks": () => json([]),
    "GET /v1/people/invites": () => json(open_invites),
    ...record("POST", "/v1/people/invites", () => json({ approval_id: "a1" } satisfies S["Asked"])),
    ...record("POST", "/v1/people/invites/i1/link", () => json({ url: "http://localhost:3000/join#tok", qr: "data:image/png;base64,AAAA" } satisfies S["InviteLink"])),
    ...record("DELETE", "/v1/people/invites/i1", () => json({ approval_id: "a2" } satisfies S["Asked"])),
  }).impl;
  await renderRouter("./app", { initialUrl: "/people" });
  jest.useRealTimers();
}

test("add someone asks for approval with the role and what they may approve", async () => {
  await open();
  await fireEvent.changeText(await screen.findByLabelText("Name"), "Sam");
  await fireEvent.press(screen.getByLabelText("Partner"));
  await fireEvent.press(screen.getByLabelText("Can approve Lists"));
  await fireEvent.press(screen.getByLabelText("Create invite"));
  await waitFor(() => expect(sent).toEqual([{ method: "POST", path: "/v1/people/invites", body: { display_name: "Sam", role: "partner", grants: ["shared_lists"] } }]));
  expect(await screen.findByText(/Approve it in Approvals/)).toBeTruthy();
});

test("an open invite shows its QR only when asked, shares the link and can be cancelled", async () => {
  const share = jest.spyOn(Share, "share").mockResolvedValue({ action: "sharedAction", activityType: undefined });
  await open();
  expect(await screen.findByText(/ends in 23 h/)).toBeTruthy();
  expect(screen.queryByLabelText("QR code for Sam's invite")).toBeNull();
  await fireEvent.press(screen.getByLabelText("Show Sam's link"));
  expect((await screen.findByLabelText("QR code for Sam's invite")).props.source).toEqual({ uri: "data:image/png;base64,AAAA" });
  await fireEvent.press(screen.getByLabelText("Share link"));
  expect(share).toHaveBeenCalledWith({ message: "http://localhost:3000/join#tok" });
  await fireEvent.press(screen.getByLabelText("Cancel Sam's invite"));
  await waitFor(() => expect(sent.at(-1)!.method).toBe("DELETE"));
});

test("two quick taps ask for one invite", async () => {
  await open();
  await fireEvent.changeText(await screen.findByLabelText("Name"), "Sam");
  let answer!: () => void;
  held = new Promise((done) => (answer = done));
  await fireEvent.press(screen.getByLabelText("Create invite"));
  await fireEvent.press(screen.getByLabelText("Create invite"));
  await act(async () => answer());
  expect(await screen.findByText(/Approve it in Approvals/)).toBeTruthy();
  expect(sent).toHaveLength(1);
});

test("an invite approved on another tab shows when you come back", async () => {
  open_invites = [];
  await open();
  await screen.findByLabelText("Name");
  expect(screen.queryByLabelText("Show Sam's link")).toBeNull();
  open_invites = [invite];
  await act(async () => router.navigate("/approvals"));
  await act(async () => router.navigate("/people"));
  expect(await screen.findByLabelText("Show Sam's link")).toBeTruthy();
});

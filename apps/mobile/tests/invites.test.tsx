import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";
import { Share } from "react-native";

import { fakeCore, json } from "./fakeCore";

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0 }),
}));

const invite = { id: "i1", display_name: "Sam", role: "flatmate", grants: [], expires_at: new Date(Date.now() + 23.5 * 3600_000).toISOString() };
let sent: { method: string; path: string; body: unknown }[];

async function open() {
  sent = [];
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  const record = (method: string, path: string, answer: () => Response) => ({
    [`${method} ${path}`]: (u: URL, body: unknown) => {
      sent.push({ method, path: u.pathname, body });
      return answer();
    },
  });
  global.fetch = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/people": () => json([]),
    "GET /v1/people/discord-blocks": () => json([]),
    "GET /v1/people/invites": () => json([invite]),
    ...record("POST", "/v1/people/invites", () => json({ approval_id: "a1" })),
    ...record("POST", "/v1/people/invites/i1/link", () => json({ url: "http://localhost:3000/join#tok", qr: "data:image/png;base64,AAAA" })),
    ...record("DELETE", "/v1/people/invites/i1", () => json({ approval_id: "a2" })),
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

import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import * as Notifications from "expo-notifications";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json, me } from "./fakeCore";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const mocked = Notifications as unknown as typeof Notifications & { __state: { granted: boolean; token: string; listeners: unknown[]; last: unknown } };
const NONE = { "GET /v1/approvals": () => json([]), "GET /v1/discord/link-requests": () => json([]), "GET /v1/me": () => json(me()) };
let core: ReturnType<typeof fakeCore>;
const original = global.fetch;
afterEach(() => (global.fetch = original));
beforeEach(() => {
  (SecureStore as unknown as { __store: Map<string, string> }).__store.clear();
  jest.clearAllMocks();
  mocked.__state.granted = false;
  mocked.__state.listeners = [];
  mocked.__state.last = null;
});

async function start(routes: Parameters<typeof fakeCore>[0], url = "/chat", registered = true) {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav Bhattacharya" }));
  if (registered) await SecureStore.setItemAsync("yeti.device-id", "dev-1");
  core = fakeCore({ ...NONE, ...routes });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
}
const pushed = () => core.calls.filter((c) => c.path === "/v1/devices/dev-1/push-token");

test("our own screen comes before iOS's prompt, and turning on sends the native APNs token", async () => {
  await start({ "PUT /v1/devices/dev-1/push-token": () => json({ ok: true }) }, "/notify");
  expect(await screen.findByRole("header", { name: "Turn on notices" })).toBeTruthy();
  expect(Notifications.requestPermissionsAsync).not.toHaveBeenCalled(); // not asked just by showing our words
  await fireEvent.press(screen.getByLabelText("Turn on notices"));
  await waitFor(() => expect(pushed()).toHaveLength(1));
  expect(Notifications.getDevicePushTokenAsync).toHaveBeenCalled(); // the native token, not getExpoPushTokenAsync
  expect(pushed()[0].body).toEqual({ token: "APNS-TOKEN-1" });
});

test("saying no to iOS sends nothing", async () => {
  (Notifications.requestPermissionsAsync as jest.Mock).mockResolvedValueOnce({ granted: false });
  await start({}, "/notify");
  await fireEvent.press(await screen.findByLabelText("Turn on notices"));
  await waitFor(() => expect(Notifications.requestPermissionsAsync).toHaveBeenCalled());
  expect(pushed()).toHaveLength(0);
});

test("at launch the token is sent when it changed and not again when it did not", async () => {
  mocked.__state.granted = true;
  await start({ "PUT /v1/devices/dev-1/push-token": () => json({ ok: true }) });
  await waitFor(() => expect(pushed()).toHaveLength(1));
  expect(await SecureStore.getItemAsync("yeti.push-token")).toBe("dev-1:APNS-TOKEN-1");
});

test("an unchanged token is not sent again", async () => {
  mocked.__state.granted = true;
  await SecureStore.setItemAsync("yeti.push-token", "dev-1:APNS-TOKEN-1");
  await start({ "PUT /v1/devices/dev-1/push-token": () => json({ ok: true }) });
  await waitFor(() => expect(Notifications.addNotificationResponseReceivedListener).toHaveBeenCalled());
  expect(pushed()).toHaveLength(0);
});

test("signing out deletes the token on core and zeroes the badge", async () => {
  await start({ "DELETE /v1/devices/dev-1/push-token": () => new Response(null, { status: 204 }), "GET /v1/dev/users": () => json([]) }, "/settings");
  await SecureStore.setItemAsync("yeti.push-token", "APNS-TOKEN-1");
  await fireEvent.press(await screen.findByLabelText("Sign out Arnav"));
  await waitFor(() => expect(core.calls.some((c) => c.method === "DELETE" && c.path === "/v1/devices/dev-1/push-token")).toBe(true));
  expect(await SecureStore.getItemAsync("yeti.push-token")).toBeNull();
  expect(Notifications.setBadgeCountAsync).toHaveBeenCalledWith(0);
});

test("the categories carry the buttons, every one needs the phone unlocked, and approvals have none", async () => {
  await start({});
  await waitFor(() => expect(Notifications.setNotificationCategoryAsync).toHaveBeenCalledTimes(4));
  const made = Object.fromEntries((Notifications.setNotificationCategoryAsync as jest.Mock).mock.calls.map(([id, actions]) => [id, actions]));
  const names = (id: string) => made[id].map((a: { buttonTitle: string }) => a.buttonTitle);
  expect(names("reminder")).toEqual(["Done", "In 1 hour"]);
  expect(names("night_before")).toEqual(["Office", "Home", "Off"]);
  expect(names("running_late")).toEqual(["Go in", "Work from home"]);
  expect(made.approval).toEqual([]);
  for (const id of ["reminder", "night_before", "running_late"])
    for (const a of made[id]) expect(a.options.isAuthenticationRequired).toBe(true);
});

test("in the foreground the system shows no banner (InAppNotices does)", async () => {
  await start({});
  await waitFor(() => expect(Notifications.setNotificationHandler).toHaveBeenCalled());
  const handler = (Notifications.setNotificationHandler as jest.Mock).mock.calls[0][0];
  expect(await handler.handleNotification()).toMatchObject({ shouldShowBanner: false, shouldShowList: false });
});

const response = (kind: string, action = "expo.modules.notifications.actions.DEFAULT") => ({
  actionIdentifier: action,
  notification: { request: { content: { data: { notice_id: "n1", kind } } } },
});
async function receive(r: unknown) {
  await waitFor(() => expect(mocked.__state.listeners.length).toBeGreaterThan(0));
  (mocked.__state.listeners[mocked.__state.listeners.length - 1] as (r: unknown) => void)(r);
}

test("a tap on an approval opens its sheet", async () => {
  const waiting: S["ApprovalOut"] = { id: "n1", summary: "Lock front door", category: "house", area: null, status: "pending", expires_at: new Date(Date.now() + 8 * 60000).toISOString(), requested_by: null, approver_id: null, outcome: null, result: null, action: { server: "ha", tool: "t", input: { name: "front door" } } };
  await start({ "GET /v1/approvals": () => json([waiting]) });
  await receive(response("approval"));
  expect(await screen.findByText("Front door")).toBeTruthy(); // the sheet's DEVICE row
  expect(screen.getByLabelText("Approve")).toBeTruthy();
});

const fromTrigger = (payload: unknown) => ({
  actionIdentifier: "expo.modules.notifications.actions.DEFAULT",
  notification: { request: { content: { data: {} }, trigger: { type: "push", payload } } },
});

test("a tap whose data is empty still opens the sheet from the raw APNs payload under body", async () => {
  const waiting: S["ApprovalOut"] = { id: "n1", summary: "Lock front door", category: "house", area: null, status: "pending", expires_at: new Date(Date.now() + 8 * 60000).toISOString(), requested_by: null, approver_id: null, outcome: null, result: null, action: { server: "ha", tool: "t", input: { name: "front door" } } };
  await start({ "GET /v1/approvals": () => json([waiting]) });
  await receive(fromTrigger({ aps: { alert: { title: "YETI" } }, body: { notice_id: "n1", kind: "approval" } }));
  expect(await screen.findByLabelText("Approve")).toBeTruthy();
});

test("a tap whose data is empty reads a flat raw payload too", async () => {
  await start({});
  await receive(fromTrigger({ aps: {}, notice_id: "n1", kind: "reminder" }));
  expect(await screen.findByText("Reminder")).toBeTruthy();
});

test("content.data wins over the raw payload", async () => {
  await start({});
  const r = fromTrigger({ body: { notice_id: "other", kind: "approval" } });
  r.notification.request.content.data = { notice_id: "n1", kind: "reminder" } as never;
  await receive(r);
  expect(await screen.findByText("Reminder")).toBeTruthy();
});

test("a tap with neither shape does nothing", async () => {
  await start({});
  await receive(fromTrigger({ aps: {} }));
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByText("Reminder")).toBeNull();
  expect(screen.queryByLabelText("Approve")).toBeNull();
});

test("a tap on any other notice opens a simple notice screen with the fixed line", async () => {
  await start({});
  await receive(response("reminder"));
  expect(await screen.findByText("Reminder")).toBeTruthy();
  expect(screen.getByLabelText("Open Chat")).toBeTruthy();
});

test("a button opens the app and runs its action once on that notice", async () => {
  await start({ "POST /v1/notices/n1/actions/in_1_hour": () => json({ ok: true, action: "in_1_hour", notice_id: "n1", already_acted: false }) });
  await receive(response("reminder", "in_1_hour"));
  await waitFor(() => expect(core.calls.filter((c) => c.method === "POST" && c.path === "/v1/notices/n1/actions/in_1_hour")).toHaveLength(1));
});

test("a notice that launched the app is handled once and cleared", async () => {
  mocked.__state.last = response("reminder");
  await start({});
  expect(await screen.findByText("Reminder")).toBeTruthy();
  expect(Notifications.clearLastNotificationResponse).toHaveBeenCalled();
});

test("the app icon shows the number of approvals waiting", async () => {
  const row = (id: string): S["ApprovalOut"] => ({ id, summary: "x", category: "house", area: null, status: "pending", expires_at: new Date(Date.now() + 60000).toISOString(), requested_by: null, approver_id: null, outcome: null, result: null });
  await start({ "GET /v1/approvals": () => json([row("a"), row("b")]) });
  await waitFor(() => expect(Notifications.setBadgeCountAsync).toHaveBeenCalledWith(2));
});

test("Settings → Notices names each kind, and Send a test notice sends one", async () => {
  mocked.__state.granted = true;
  await start({
    "GET /v1/notices/settings": () => json([{ kind: "reminder", channel: "phone" }, { kind: "night_before", channel: "both" }]),
    "PATCH /v1/notices/settings": () => json([]),
    "POST /v1/notices/test": () => json({ status: "sent", notice_id: "t1" }),
  }, "/settings");
  expect(await screen.findByText("REMINDERS")).toBeTruthy();
  expect(screen.getByText("OFFICE OR HOME TOMORROW")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Reminders: Discord"));
  await waitFor(() => expect(core.calls.find((c) => c.method === "PATCH" && c.path === "/v1/notices/settings")?.body).toEqual({ settings: [{ kind: "reminder", channel: "discord" }] }));
  await fireEvent.press(screen.getByText("Send test notice"));
  expect(await screen.findByText("Test notice sent. It shows when the app is closed.")).toBeTruthy();
});

test("Settings offers to turn notices on when iOS has not allowed them", async () => {
  await start({ "GET /v1/notices/settings": () => json([]) }, "/settings");
  expect(await screen.findByText("Turn on notices on this iPhone")).toBeTruthy();
});

test("signing out doesn't wait for a core that never answers", async () => {
  await start({ "DELETE /v1/devices/dev-1/push-token": () => new Promise<Response>(() => {}), "GET /v1/dev/users": () => json([]) }, "/settings");
  await fireEvent.press(await screen.findByLabelText("Sign out Arnav"));
  await screen.findByText("Who's this phone for?", {}, { timeout: 6000 });
}, 10_000);

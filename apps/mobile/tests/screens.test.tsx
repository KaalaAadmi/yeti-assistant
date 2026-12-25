import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";
import { Linking } from "react-native";
import type { components } from "@yeti/api-client";

import DeviceKey from "../modules/device-key";
import { fakeCore, json, me, sse, USERS } from "./fakeCore";

type S = components["schemas"];

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

let core: ReturnType<typeof fakeCore>;
const original = global.fetch;
afterEach(() => {
  global.fetch = original;
});

async function signedInAs(role: string, name: string) {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role, name }));
}
beforeEach(async () => {
  (SecureStore as unknown as { __store: Map<string, string> }).__store.clear();
  jest.clearAllMocks();
});

async function start(routes: Parameters<typeof fakeCore>[0], url = "/") {
  core = fakeCore(routes);
  global.fetch = core.impl;
  const view = await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers(); // renderRouter fakes timers, and a stream needs real turns to deliver its chunks
  return view;
}

const NONE = { "GET /v1/approvals": () => json([]), "GET /v1/discord/link-requests": () => json([]) };

test("the picker lists the dev users and signing in opens Chat", async () => {
  await start({ ...NONE, "GET /v1/dev/users": () => json(USERS), "POST /v1/dev/sign-in": () => new Response(null, { status: 204 }) });
  expect(await screen.findByText("Who's this phone for?")).toBeTruthy();
  await fireEvent.press(await screen.findByLabelText("Marco, flatmate"));
  expect(await screen.findByText("Morning, Marco.")).toBeTruthy();
  expect(core.calls.some((c) => c.method === "POST" && c.path === "/v1/dev/sign-in")).toBe(true);
  expect(JSON.parse((await SecureStore.getItemAsync("yeti.dev-user"))!)).toEqual({ role: "flatmate", name: "Marco" });
});

test("the picker says so when core is off", async () => {
  global.fetch = jest.fn(async () => {
    throw new TypeError("Network request failed");
  }) as unknown as typeof fetch;
  await renderRouter("./app");
  expect(await screen.findByText("I can't reach YETI right now. Is core running?")).toBeTruthy();
});

test("a streamed reply split across chunks reads whole, and shows (demo data)", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  const done: S["ChatDone"] = { turn_id: "t", conversation_id: "c", data_class: "personal", demo: true, status: "ok", cut_off: false, spoken: null, sources: [] };
  const whole = 'event: text\ndata: {"text": "Hel"}\n\nevent: text\ndata: {"text": "lo there"}\n\n';
  await start({
    ...NONE,
    "POST /v1/chat": () => sse(whole.slice(0, 20), whole.slice(20, 55), whole.slice(55), `event: done\ndata: ${JSON.stringify(done)}\n\n`),
  }, "/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "hi");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByText("Hello there")).toBeTruthy();
  expect(await screen.findByText("(demo data)")).toBeTruthy();
});

test("a failed reply shows the plain error and can be tried again", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  let calls = 0;
  await start({ ...NONE, "POST /v1/chat": () => (++calls === 1 ? new Response("", { status: 500 }) : sse('event: text\ndata: {"text": "Back."}\n\n')) }, "/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "hi");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByText("Something went wrong on the server. Please try again.")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Try again"));
  expect(await screen.findByText("Back.")).toBeTruthy();
});

test("a reply that fails at once still shows the orb first, then the failed state", async () => {
  // Mutation: drop the orb from the reply bubble and the first assertion fails.
  await signedInAs("owner", "Arnav Bhattacharya");
  let fail: (r: Response) => void = () => {};
  await start({ ...NONE, "POST /v1/chat": () => new Promise<Response>((r) => (fail = r)) }, "/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "hi");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByTestId("orb-thinking")).toBeTruthy(); // before core has said anything
  fail(new Response("", { status: 500 }));
  expect(await screen.findByText("Something went wrong on the server. Please try again.")).toBeTruthy();
  expect(screen.getByTestId("orb-failed")).toBeTruthy();
  expect(screen.queryByTestId("orb-thinking")).toBeNull();
});

test("a cut-off reply keeps its text, says Cut off, and Continue asks for the rest in the same conversation", async () => {
  // Mutation: drop cutOff from useChat and Continue never appears.
  await signedInAs("owner", "Arnav Bhattacharya");
  const done = (cut_off: boolean) => `event: done\ndata: ${JSON.stringify({ turn_id: "t", conversation_id: "c1", data_class: "public", demo: false, status: "ok", cut_off, spoken: null, sources: [] } satisfies S["ChatDone"])}\n\n`;
  const bodies: { message: string; conversation_id: string | null }[] = [];
  await start({
    ...NONE,
    "POST /v1/chat": (_u, body) => {
      bodies.push(body as (typeof bodies)[number]);
      return bodies.length === 1
        ? sse('event: text\ndata: {"text": "The first half"}\n\n', done(true))
        : sse('event: text\ndata: {"text": " and the rest."}\n\n', done(false));
    },
  }, "/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "tell me everything");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByText("The first half")).toBeTruthy();
  expect(await screen.findByText("Cut off")).toBeTruthy();
  expect(screen.queryByText("That didn't work")).toBeNull();
  expect(screen.queryByLabelText("Try again")).toBeNull();
  await fireEvent.press(await screen.findByLabelText("Continue"));
  expect(await screen.findByText(" and the rest.")).toBeTruthy();
  expect(bodies[1]).toEqual({ message: "Continue", conversation_id: "c1" });
  await waitFor(() => expect(screen.queryByLabelText("Continue")).toBeNull());
});

test("two failed messages in a row both stay in the history", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE, "POST /v1/chat": () => new Response("", { status: 500 }) }, "/chat");
  for (const text of ["first question", "second question"]) {
    await fireEvent.changeText(await screen.findByLabelText("Message"), text);
    await fireEvent.press(screen.getByLabelText("Send"));
    await waitFor(() => expect(screen.getAllByLabelText("Try again").length).toBeGreaterThan(0));
  }
  expect(screen.getByText("first question")).toBeTruthy();
  expect(screen.getByText("second question")).toBeTruthy();
});

test("an unreachable core in Chat says so", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE }, "/chat");
  global.fetch = jest.fn(async () => {
    throw new TypeError("Network request failed");
  }) as unknown as typeof fetch;
  await fireEvent.changeText(await screen.findByLabelText("Message"), "hi");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByText("I can't reach YETI right now. Is core running?")).toBeTruthy();
});

test("a guest sees chat and no tab bar", async () => {
  await signedInAs("guest", "Jess");
  await start({ ...NONE }, "/chat");
  expect(await screen.findByText("Morning, Jess.")).toBeTruthy();
  expect(screen.queryByText("Approvals")).toBeNull();
  expect(screen.queryByText("More")).toBeNull();
  expect(screen.queryAllByLabelText(/Try asking|When should I leave/)).toHaveLength(0);
});

test("the owner sees all three tabs", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE }, "/chat");
  expect(await screen.findByText("Chat")).toBeTruthy();
  expect(screen.getAllByText("Approvals").length).toBeGreaterThan(0);
  expect(screen.getAllByText("More").length).toBeGreaterThan(0);
});

const FRONT_DOOR = { server: "home-assistant", tool: "intent__HassTurnOn", input: { name: "front door" }, device: "front door lock" };
const PENDING: S["ApprovalOut"] = {
  id: "ap1", summary: "Lock front door", action: FRONT_DOOR, category: "house", area: "front door", status: "pending",
  expires_at: new Date(Date.now() + 8 * 60000).toISOString(), requested_by: "2", approver_id: null, outcome: null, result: null,
};

async function openApprovalSheet() {
  await signedInAs("owner", "Arnav Bhattacharya");
  await SecureStore.setItemAsync("yeti.device-id", "dev-1");
  const proofs: unknown[] = [];
  await start({
    "GET /v1/approvals": () => json([PENDING]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/approvals/ap1/device-challenge": (u) => json({ device_id: "dev-1", nonce: "N1", message: `msg-${u.searchParams.get("decision")}`, expires_in: 120 }),
    "POST /v1/approvals/ap1/decision": (_u, body) => {
      proofs.push(body);
      return json({ ran: true, approval: { ...PENDING, status: (body as { decision: string }).decision === "reject" ? "rejected" : "approved", result: "The front door is locked." } });
    },
  }, "/approvals");
  await fireEvent.press(await screen.findByLabelText(/Lock front door/));
  return proofs;
}

test("an approval that has run out says when it expired and offers no Approve", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  const gone = { ...PENDING, expires_at: new Date(Date.now() - 60000).toISOString() };
  await start({ "GET /v1/approvals": () => json([gone]), "GET /v1/discord/link-requests": () => json([]) }, "/approvals");
  await fireEvent.press(await screen.findByLabelText(/Lock front door.*Expired/));
  expect(screen.getAllByText(/Expired at \d\d:\d\d/).length).toBeGreaterThan(1); // the card and the sheet
  expect(screen.queryByText("Approve")).toBeNull();
  expect(screen.queryByText("Reject")).toBeNull();
  expect(screen.queryByText(/min left|Expires in/)).toBeNull();
});

test("the sheet says what it touches and what it does in plain words, with the raw lines folded", async () => {
  await openApprovalSheet();
  expect(await screen.findByText("Front door lock")).toBeTruthy(); // DEVICE: what the action touches
  expect(screen.getByText("Lock")).toBeTruthy(); // ACTION: a plain verb
  expect(screen.queryByText("This iPhone")).toBeNull(); // the phone is in "Signed by" only
  expect(screen.getByText("Signed by: This iPhone · Secure Enclave")).toBeTruthy(); // its own line
  for (const raw of ["Server: home-assistant", "Tool: intent__HassTurnOn"]) expect(screen.queryByText(raw)).toBeNull();
  await fireEvent.press(screen.getByLabelText("Details"));
  expect(screen.getByText("Server: home-assistant")).toBeTruthy();
  expect(screen.getByText("Tool: intent__HassTurnOn")).toBeTruthy();
});

test("the sheet shows a live expiry countdown", async () => {
  // Mutation: print the minutes only, or drop the seconds padding.
  await openApprovalSheet();
  expect(await screen.findByText(/^Expires in [78]m \d\ds$/)).toBeTruthy();
});

test("approving signs the challenge with the device key and sends the proof", async () => {
  const proofs = await openApprovalSheet();
  await fireEvent.press(await screen.findByLabelText("Approve"));
  expect(await screen.findByText("Approved")).toBeTruthy();
  expect(DeviceKey.sign).toHaveBeenCalledWith("approval", "msg-approve");
  expect(proofs).toEqual([{ decision: "approve", proof: { kind: "device_key", device_id: "dev-1", nonce: "N1", signature: "SIGNATURE" } }]);
  expect(screen.getByText("The front door is locked.")).toBeTruthy();
});

test("rejecting is signed too", async () => {
  const proofs = await openApprovalSheet();
  await fireEvent.press(await screen.findByLabelText("Reject"));
  expect(await screen.findByText("Rejected")).toBeTruthy();
  expect(DeviceKey.sign).toHaveBeenCalledWith("approval", "msg-reject");
  expect((proofs[0] as { decision: string }).decision).toBe("reject");
});

test("backing out of Face ID changes nothing", async () => {
  const proofs = await openApprovalSheet();
  (DeviceKey.sign as jest.Mock).mockRejectedValueOnce(Object.assign(new Error("x"), { code: "Cancelled" }));
  await fireEvent.press(await screen.findByLabelText("Approve"));
  await waitFor(() => expect(DeviceKey.sign).toHaveBeenCalled());
  expect(proofs).toEqual([]);
  expect(screen.queryByText("Approved")).toBeNull();
});

test("a key that Face ID changes invalidated says to register again", async () => {
  await openApprovalSheet();
  (DeviceKey.sign as jest.Mock).mockRejectedValueOnce(Object.assign(new Error("x"), { code: "KeyGone" }));
  await fireEvent.press(await screen.findByLabelText("Approve"));
  expect(await screen.findByText("This iPhone's approval key isn't valid any more. Register it again.")).toBeTruthy();
});

test("the Simulator can't make an approval key and says so", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  (DeviceKey.createKey as jest.Mock).mockRejectedValueOnce(Object.assign(new Error("x"), { code: "NeedsRealDevice" }));
  await start({ ...NONE }, "/register");
  await fireEvent.press(await screen.findByLabelText("Register with Face ID"));
  expect(await screen.findByText("Approvals need a real iPhone")).toBeTruthy();
  expect(screen.getByText(/The Simulator has no Secure Enclave/)).toBeTruthy();
});

test("registering sends the public key and keeps the device id", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE, "POST /v1/devices/approval-key": () => json({ id: "dev-9", person: "Arnav", platform: "ios", last_seen: null, yours: true, status: "active" } satisfies S["PhoneOut"]) }, "/register");
  await fireEvent.press(await screen.findByLabelText("Register with Face ID"));
  await waitFor(async () => expect(await SecureStore.getItemAsync("yeti.device-id")).toBe("dev-9"));
  expect(core.calls.find((c) => c.path === "/v1/devices/approval-key")?.body).toEqual({ platform: "ios", public_key: "PUBLICKEY" });
});

test("settings loads the person and saves a style", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE, "GET /v1/me": () => json(me()), "PATCH /v1/me/settings": () => json(me({ personality: "tired" })) }, "/settings");
  expect(await screen.findByText("Arnav Bhattacharya")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Tired"));
  await fireEvent.press(screen.getByLabelText("Save"));
  expect(await screen.findByText("Saved.")).toBeTruthy();
  expect(core.calls.find((c) => c.method === "PATCH")?.body).toEqual({ personality: "tired", address: "sir" });
});

const ROUTINES: S["RoutineOut"][] = [
  { name: "morning", enabled: true, config: {} },
  { name: "night_checkin", enabled: false, config: {} },
];

test("settings has the web's rows: how it calls you, mornings, calendars and who sees where you are", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  const patches: unknown[] = [];
  const calendars: S["CalendarOut"][] = [{ id: "c1", summary: "Home", ticked: true }, { id: "c2", summary: "Work", ticked: false }];
  await start({
    ...NONE,
    "GET /v1/me": () => json(me()),
    "GET /v1/routines": () => json(ROUTINES),
    "PATCH /v1/routines/night_checkin": (_u, body) => (patches.push(body), json({ ...ROUTINES[1], enabled: true })),
    "GET /v1/connect/google": () => json({ configured: true, connected: true, needs_reconnect: false, unreachable: false, calendars } satisfies S["ConnectionOut"]),
    "PATCH /v1/connect/google/calendars": (_u, body) => (patches.push(body), json(calendars.map((c) => ({ ...c, ticked: true })))),
    "GET /v1/location/shares": () => json({ shared_with: [{ viewer_id: "9", viewer_name: "Priya", created_at: "x" }], could_share_with: [{ id: "3", display_name: "Marco" }] } satisfies S["Shares"]),
    "DELETE /v1/location/shares/9": () => new Response(null, { status: 204 }),
  }, "/settings");
  expect(await screen.findByLabelText("YETI calls you")).toBeTruthy(); // the address row
  await fireEvent.press(await screen.findByLabelText("Ask about tomorrow")); // the brief and the night-before ask
  await fireEvent.press(await screen.findByLabelText("Work"));
  expect(patches).toEqual([{ enabled: true }, { ids: ["c1", "c2"] }]);
  expect(await screen.findByText("Priya")).toBeTruthy();
  expect(screen.getByLabelText("Morning brief and leave-by reminders").props.accessibilityState.checked).toBe(true);
  await fireEvent.press(screen.getAllByText("Stop")[0]);
  await waitFor(() => expect(core.calls.some((c) => c.method === "DELETE" && c.path === "/v1/location/shares/9")).toBe(true));
});

test("a server with no Google set up shows no calendar section", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE, "GET /v1/me": () => json(me()), "GET /v1/connect/google": () => json({ configured: false, connected: false, needs_reconnect: false, unreachable: false, calendars: [] } satisfies S["ConnectionOut"]) }, "/settings");
  await screen.findByText("Arnav Bhattacharya");
  expect(screen.queryByText("CALENDAR")).toBeNull();
});

test("signing out deletes the approval key and the saved sign-in", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({ ...NONE, "GET /v1/me": () => json(me()), "GET /v1/dev/users": () => json(USERS) }, "/settings");
  await screen.findByText("Arnav Bhattacharya");
  await fireEvent.press(screen.getByLabelText("Sign out Arnav"));
  expect(DeviceKey.deleteKey).toHaveBeenCalledWith("approval");
  expect(await SecureStore.getItemAsync("yeti.dev-user")).toBeNull();
});

const PHONES = (status: S["PhoneOut"]["status"]): S["PhoneOut"][] => [
  { id: "d-mine", person: "Arnav", platform: "ios", status, yours: true },
  { id: "d-other", person: "Arnav", platform: "ios", status: "active", yours: true },
];

test.each<[S["PhoneOut"]["status"], string]>([
  ["active", "Active"],
  ["pending", "Waiting for approval from your web app · code D-MI"],
])("Settings says a %s phone is '%s' and lists the person's phones", async (status, words) => {
  // Mutation: print the raw status, or ignore which phone is this one.
  await signedInAs("owner", "Arnav Bhattacharya");
  await SecureStore.setItemAsync("yeti.device-id", "d-mine");
  await start({ ...NONE, "GET /v1/me": () => json(me()), "GET /v1/devices": () => json(PHONES(status)), "GET /v1/notices/settings": () => json([]) }, "/settings");
  // once under "Approvals with Face ID" (this phone) and once in the list
  // under "Approvals with Face ID" (this phone, by the id it kept, with its code) and in the list
  expect((await screen.findAllByText(words)).length).toBeGreaterThanOrEqual(1);
  expect(screen.getAllByText(new RegExp(`^${words.split(" · code")[0]}`)).length).toBeGreaterThanOrEqual(2);
  expect(screen.getAllByText("Remove")).toHaveLength(2);
});

test("Settings says Not registered on a phone that has no key, and Remove asks core to delete that phone", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  await start({
    ...NONE,
    "GET /v1/me": () => json(me()),
    "GET /v1/devices": () => json(PHONES("active")),
    "GET /v1/notices/settings": () => json([]),
    "DELETE /v1/devices/d-other": () => new Response(null, { status: 204 }),
  }, "/settings");
  expect(await screen.findByText("Not registered")).toBeTruthy();
  await fireEvent.press(screen.getAllByText("Remove")[1]);
  await waitFor(() => expect(core.calls.some((c) => c.method === "DELETE" && c.path === "/v1/devices/d-other")).toBe(true));
});

test("a reply's sources are chips, and an address in it is a link; both open in the browser", async () => {
  await signedInAs("owner", "Arnav Bhattacharya");
  const opened = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  const done: components["schemas"]["ChatDone"] = {
    turn_id: "t", conversation_id: "c", data_class: "public", demo: false, status: "ok", cut_off: false, spoken: null,
    sources: [{ title: "Luas service updates", url: "https://example.com/luas" }],
  };
  await start({ ...NONE, "POST /v1/chat": () => sse('event: text\ndata: {"text": "See https://example.org/a."}\n\n', `event: done\ndata: ${JSON.stringify(done)}\n\n`) }, "/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "is the Luas running?");
  await fireEvent.press(screen.getByLabelText("Send"));
  await fireEvent.press(await screen.findByRole("link", { name: "Luas service updates" }));
  await fireEvent.press(screen.getByRole("link", { name: "https://example.org/a" }));
  expect(opened.mock.calls).toEqual([["https://example.com/luas"], ["https://example.org/a"]]);
});

test("another phone waiting under your name shows no code to compare with a card", async () => {
  // Mutation: build the code from core's list. A swapped-in key's code would then match its card.
  const theirs = { id: "9f78979d-af2c", person: "Arnav", platform: "ios", status: "pending", yours: true, last_seen: null } satisfies S["PhoneOut"];
  await signedInAs("owner", "Arnav Bhattacharya");
  await SecureStore.setItemAsync("yeti.device-id", "d-mine");
  await start({ ...NONE, "GET /v1/me": () => json(me()), "GET /v1/devices": () => json([theirs]), "GET /v1/notices/settings": () => json([]) }, "/settings");
  expect(await screen.findByText("Waiting for approval from your web app")).toBeTruthy();
  expect(screen.getByText("Not registered")).toBeTruthy();
  expect(screen.queryByText(/code /)).toBeNull();
});

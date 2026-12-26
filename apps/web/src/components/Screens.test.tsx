import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Shell } from "./Shell";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("@/passkey", () => ({
  passkeysSupported: () => true,
  createPasskey: async () => ({ id: "new-key" }),
  signWithPasskey: async () => ({ id: "signed" }),
}));

const USERS: S["DevUser"][] = [
  { id: "1", display_name: "Arnav", role: "owner" },
  { id: "3", display_name: "Marco", role: "flatmate" },
  { id: "4", display_name: "Jess", role: "guest" },
];
const APPROVAL: S["ApprovalOut"] = { requested_by: null, approver_id: null, id: "a1", category: "shared_house", area: "house_devices", result: null, summary: "Turn on garage lights", status: "pending", outcome: null, expires_at: "2030-01-01T00:00:00Z" };
const PERSON: S["PersonOut"] = { id: "p1", display_name: "Marco", email: null, role: "flatmate", grants: [] as string[], version: "v1", discord_linked: false };

type Call = { url: string; method: string; headers: Record<string, string>; body: unknown };
let calls: Call[];
let passkeys = 1;
let sharing = false;
let google = false;
let discordLinked = false;
let linkRequests: S["LinkRequestOut"][] = [];
let blocks: S["DiscordBlock"][] = [];
let phones: S["PhoneOut"][] = [];
let noticeRows: S["NoticeSettingOut"][] = [];
const CALENDARS: S["CalendarOut"][] = [
  { id: "primary", summary: "Marco", ticked: false },
  { id: "house", summary: "House", ticked: false },
];

async function respond(request: Request): Promise<Response> {
  const json = (body: Body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
  const { pathname } = new URL(request.url);
  const m = request.method;
  if (pathname === "/v1/auth/config") return json({ dev_login: true, issuer: null, client_id: null });
  if (pathname === "/v1/dev/users") return json(USERS);
  if (pathname === "/v1/approvals") return json([APPROVAL]);
  if (pathname === "/v1/passkeys" && m === "GET") return json({ count: passkeys } satisfies S["PasskeyCount"]);
  if (pathname === "/v1/passkeys/options") return json({ challenge: "c" });
  if (pathname === "/v1/passkeys") return json({ count: 1 });
  if (pathname === "/v1/approvals/a1/challenge") return json({ challenge: "c" });
  if (pathname === "/v1/approvals/a1/decision")
    return json({ approval: { ...APPROVAL, status: "approved", outcome: "ran", result: "Garage lights are on." }, ran: true } satisfies S["DecisionOut"]);
  if (pathname === "/v1/history")
    return json([{ id: "h1", channel: "web", created_at: "2030-01-01T00:00:00Z", data_class: null, input_text: "garage lights", reply_text: null, status: "awaiting_approval", masked: false, used_fake_data: true, user_id: "3", user_name: "Marco", tool_calls: [{ server: "home-assistant", tool: "HassTurnOn", risk: "sensitive", result: "awaiting_approval", approval_id: "a1", approval_status: "pending", created_at: "2030-01-01T00:00:00Z", duration_ms: 1, output_summary: null }] }]);
  if (pathname === "/v1/me") return json({ id: "3", display_name: "Marco", role: "flatmate", personality: "composed", address: null, discord_linked: discordLinked, via_tailscale: true } satisfies S["MeOut"]);
  if (pathname === "/v1/me/discord" && m === "DELETE") return (discordLinked = false), new Response(null, { status: 204 });
  if (pathname === "/v1/discord/link-requests") return json(linkRequests);
  if (pathname === "/v1/discord/link-requests/r1/challenge") return json({ challenge: "c" });
  if (pathname === "/v1/discord/link-requests/r1/decision") return (linkRequests = []), json({ id: "r1", discord_name: "marco", expires_at: "2030-01-01T00:00:00Z" });
  if (pathname === "/v1/devices" && m === "GET") return json(phones);
  if (pathname.startsWith("/v1/devices/") && m === "DELETE") return (phones = phones.filter((p) => (p as { id: string }).id !== pathname.split("/").pop())), new Response(null, { status: 204 });
  if (pathname === "/v1/notices/settings") return json(noticeRows);
  if (pathname === "/v1/people/discord-blocks") return json(blocks);
  if (pathname === "/v1/people/discord-blocks/d9" && m === "DELETE") return (blocks = []), new Response(null, { status: 204 });
  if (pathname === "/v1/people/p1/discord" && m === "DELETE") return (discordLinked = false), new Response(null, { status: 204 });
  if (pathname === "/v1/me/settings") return json({ id: "3", display_name: "Marco", role: "flatmate", personality: "tired", address: "Mr Marco", discord_linked: false, via_tailscale: true } satisfies S["MeOut"]);
  if (pathname === "/v1/location/shares" || pathname === "/v1/location/shares/p2") {
    if (m === "POST") sharing = true;
    if (m === "DELETE") sharing = false;
    const priya = { viewer_id: "p2", viewer_name: "Priya", created_at: "2030-01-01T00:00:00Z" };
    return json((sharing ? { shared_with: [priya], could_share_with: [] } : { shared_with: [], could_share_with: [{ id: "p2", display_name: "Priya" }] }) satisfies S["Shares"]);
  }
  if (pathname === "/v1/location/people") return json([{ person_id: "p3", person: "Arnav", zone: "Office", since: null, changes: [{ zone: "Office", event: "arrive", at: "2030-01-01T09:52:00Z" }] }] satisfies S["SharedLocation"][]);
  if (pathname === "/v1/connect/google/start") return json({ url: "https://accounts.example/auth?state=s1" });
  if (pathname === "/v1/connect/google/calendars") {
    const ids = (JSON.parse(await request.clone().text()) as { ids: string[] }).ids;
    return json(CALENDARS.map((c) => ({ ...c, ticked: ids.includes(c.id) })));
  }
  if (pathname === "/v1/connect/google" && m === "DELETE") {
    google = false;
    return new Response(null, { status: 204 });
  }
  if (pathname === "/v1/connect/google")
    return json({ configured: true, connected: google, needs_reconnect: false, unreachable: false, calendars: google ? CALENDARS : [] });
  if (pathname === "/v1/people/invites") return json([]);
  if (pathname === "/v1/people/removed") return json([]);
  if (pathname === "/v1/people") return json(m === "POST" ? { ...PERSON, display_name: "Sam" } : [{ ...PERSON, discord_linked: discordLinked }]);
  if (pathname === "/v1/notes") return json([{ id: "n1", scope: "personal", title: null, body: "Buy oat milk", mine: true, can_delete: true, created_at: "2030-01-01T00:00:00Z", updated_at: "2030-01-01T00:00:00Z" }]);
  if (pathname === "/v1/notes/n1") return json({});
  if (pathname === "/v1/memories") return json([{ id: "d1", text: "Marco likes whole milk", data_class: "personal" }]);
  if (pathname === "/v1/memories/d1") return json({ id: "d1", text: "Marco likes semi-skimmed milk", data_class: "personal" });
  if (pathname === "/v1/proposals") return json([{ id: "q1", kind: "memory", target_path: "Home/Wifi.md", diff: "+new", reason: "The password changed", status: "open", created_at: "2030-01-01T00:00:00Z", decided_at: null }]);
  if (pathname === "/v1/proposals/q1/decision") return json({});
  if (pathname === "/v1/people/p1") return json(PERSON);
  return new Response("{}", { status: 404 });
}

beforeEach(() => {
  calls = [];
  passkeys = 1;
  sharing = false;
  discordLinked = false;
  linkRequests = [];
  blocks = [];
  phones = [];
  noticeRows = [];
  window.sessionStorage.clear();
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const text = await request.clone().text();
    calls.push({ url: new URL(request.url).pathname, method: request.method, headers: Object.fromEntries(request.headers), body: text ? JSON.parse(text) : undefined });
    return respond(request);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function signInAs(name: RegExp) {
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name }));
}

test("approving asks for a challenge, signs it, then sends the decision", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: /^Approvals/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Approve" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Garage lights are on."));
  const paths = calls.map((c) => `${c.method} ${c.url}`);
  expect(paths.indexOf("GET /v1/approvals/a1/challenge")).toBeLessThan(paths.indexOf("POST /v1/approvals/a1/decision"));
  expect(calls.find((c) => c.url.endsWith("/decision"))!.body).toEqual({ decision: "approve", proof: { kind: "passkey", credential: { id: "signed" } } });
});

test("a browser with no passkey is asked to register one", async () => {
  passkeys = 0;
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: /^Approvals/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Register this browser" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("This browser is registered."));
});

test("guests have no Approvals page", async () => {
  await signInAs(/Jess/);
  await screen.findByLabelText("Message");
  expect(screen.queryByRole("button", { name: /^Approvals/ })).not.toBeInTheDocument();
});

test("history shows a request with its tool call", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "History" }));
  expect(await screen.findByText(/home-assistant\.HassTurnOn \(sensitive\)/)).toBeInTheDocument();
});

test("only the owner has People; a grant is a PATCH", async () => {
  await signInAs(/Marco/);
  await screen.findByLabelText("Message");
  expect(screen.queryByRole("button", { name: "People" })).not.toBeInTheDocument();
  cleanup();
  window.sessionStorage.clear();

  await signInAs(/Arnav/);
  await userEvent.click(await screen.findByRole("button", { name: "People" }));
  await userEvent.click(await within(await screen.findByRole("table")).findByRole("checkbox", { name: "Devices" }));
  await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
  expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ grants: ["house_devices"], version: "v1" });
});

test("settings loads your own style and saves a change with a PATCH; a guest has no Settings", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Style" }), "tired");
  await userEvent.type(screen.getByLabelText("Call me"), "Mr Marco");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Saved."));
  expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ personality: "tired", address: "Mr Marco" });
  cleanup();
  window.sessionStorage.clear();

  await signInAs(/Jess/);
  await screen.findByLabelText("Message");
  expect(screen.queryByRole("button", { name: "Settings" })).not.toBeInTheDocument();
});

test("location: you see who shares with you, share with one person and stop with one tap", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  expect(await screen.findByText(/Arnav: Office/)).toBeInTheDocument();
  await userEvent.click(await screen.findByRole("button", { name: "Share with Priya" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/v1/location/shares")!.body).toEqual({ viewer_id: "p2" }));
  await userEvent.click(await screen.findByRole("button", { name: "Stop sharing with Priya" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/location/shares/p2")).toBe(true));
});

test("notes: add one just for you, delete it; a guest has no Notes or Memory; only the owner has Proposals", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Notes" }));
  expect(await screen.findByText(/Buy oat milk/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("New note"), "Call the plumber");
  await userEvent.click(screen.getByRole("button", { name: "Add note" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/v1/notes")!.body).toEqual({ body: "Call the plumber", scope: "personal" }));
  await userEvent.click(await screen.findByRole("button", { name: /Delete note/ }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH" && c.url === "/v1/notes/n1")!.body).toEqual({ deleted: true }));
  expect(screen.queryByRole("button", { name: "Proposals" })).not.toBeInTheDocument();
  cleanup();
  window.sessionStorage.clear();

  await signInAs(/Jess/);
  await screen.findByLabelText("Message");
  expect(screen.queryByRole("button", { name: "Notes" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Memory" })).not.toBeInTheDocument();
});

test("memory: correct a fact with a PATCH and forget one with a DELETE", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Memory" }));
  await userEvent.click(await screen.findByRole("button", { name: /^Edit Marco likes whole milk/ }));
  const box = screen.getByLabelText("Memory text");
  await userEvent.clear(box);
  await userEvent.type(box, "Marco likes semi-skimmed milk");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH" && c.url === "/v1/memories/d1")!.body).toEqual({ text: "Marco likes semi-skimmed milk" }));
  await userEvent.click(await screen.findByRole("button", { name: /^Forget / }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/memories/d1")).toBe(true));
});

test("proposals: the owner sees the diff and approves; nothing is applied by loading the page", async () => {
  await signInAs(/Arnav/);
  await userEvent.click(await screen.findByRole("button", { name: "Proposals" }));
  expect(await screen.findByText("The password changed")).toBeInTheDocument();
  expect(calls.some((c) => c.method === "POST" && c.url.includes("decision"))).toBe(false);
  await userEvent.click(screen.getByRole("button", { name: "Approve Home/Wifi.md" }));
  await waitFor(() => expect(calls.find((c) => c.url === "/v1/proposals/q1/decision")!.body).toEqual({ decision: "approve" }));
});

test("calendar: connect sends you to Google, then you tick calendars and can disconnect", async () => {
  const assign = vi.fn();
  vi.stubGlobal("location", { ...window.location, assign, search: "", pathname: "/" });
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  await userEvent.click(await screen.findByRole("button", { name: "Connect Google" }));
  await waitFor(() => expect(assign).toHaveBeenCalledWith("https://accounts.example/auth?state=s1"));
  cleanup();
  window.sessionStorage.clear();

  google = true;
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  await userEvent.click(await screen.findByRole("checkbox", { name: "House" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH" && c.url === "/v1/connect/google/calendars")!.body).toEqual({ ids: ["house"] }));
  expect(await screen.findByRole("checkbox", { name: "House" })).toBeChecked();
  await userEvent.click(screen.getByRole("button", { name: "Disconnect Google" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/connect/google")).toBe(true));
  expect(await screen.findByRole("button", { name: "Connect Google" })).toBeInTheDocument();
  vi.unstubAllGlobals();
});

test("a Discord link request is approved with a passkey", async () => {
  linkRequests = [{ id: "r1", discord_name: "marco#1", expires_at: "2030-01-01T00:00:00Z" }];
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: /^Approvals/ }));
  expect(await screen.findByText("Link Discord account marco#1 to you?")).toBeInTheDocument();
  await userEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Linked."));
  const paths = calls.map((c) => `${c.method} ${c.url}`);
  expect(paths.indexOf("GET /v1/discord/link-requests/r1/challenge")).toBeLessThan(paths.indexOf("POST /v1/discord/link-requests/r1/decision"));
  expect(calls.find((c) => c.url === "/v1/discord/link-requests/r1/decision")!.body).toEqual({ decision: "approve", proof: { kind: "passkey", credential: { id: "signed" } } });
});

test("settings: a linked person can unlink Discord", async () => {
  discordLinked = true;
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  await userEvent.click(await screen.findByRole("button", { name: "Unlink Discord" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/me/discord")).toBe(true));
  expect(screen.queryByRole("button", { name: "Unlink Discord" })).not.toBeInTheDocument();
});

test("people: the owner unlinks someone and lets a blocked account ask again", async () => {
  discordLinked = true;
  blocks = [{ discord_id: "d9", discord_name: "mallory", rejections: 3 }];
  await signInAs(/Arnav/);
  await userEvent.click(await screen.findByRole("button", { name: "People" }));
  await userEvent.click(await screen.findByRole("button", { name: "Unlink Marco's Discord" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/people/p1/discord")).toBe(true));
  await userEvent.click(await screen.findByRole("button", { name: "Allow mallory to ask again" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/people/discord-blocks/d9")).toBe(true));
});

test("Settings lists your phones in plain words with Remove, and People lets Arnav remove anyone's", async () => {
  // Mutation: print the raw status, or drop the DELETE call from removeDevice.
  phones = [
    { id: "d1aa9f00-0000", person: "Marco", platform: "ios", status: "pending", yours: true },
    { id: "d2", person: "Marco", platform: "ios", status: "active", yours: true },
  ];
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  expect(await screen.findByText(/Waiting for approval from your web app/)).toBeInTheDocument();
  // a code built from core's list would match a swapped-in key's card, so the list has none
  expect(screen.queryByText(/code D1AA/)).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Remove device d1aa9f00-0000" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/devices/d1aa9f00-0000")).toBe(true));
  await waitFor(() => expect(screen.queryByText(/Waiting for approval from your web app/)).not.toBeInTheDocument());
  cleanup();
  window.sessionStorage.clear();

  phones = [
    { id: "d3", person: "Marco", platform: "ios", status: "active", yours: false },
    { id: "d4", person: "Marco", platform: "ios", status: "pending", yours: false },
  ];
  await signInAs(/Arnav/);
  await userEvent.click(await screen.findByRole("button", { name: "People" }));
  expect(await screen.findByText(/iPhone \(waiting for approval\)/)).toBeInTheDocument();
  expect(screen.getByText(/iPhone \(active\)/)).toBeInTheDocument();
  await userEvent.click((await screen.findAllByRole("button", { name: "Remove phone for Marco" }))[0]);
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/devices/d3")).toBe(true));
});

test("Settings, Notices lets you pick the channel for a kind and send a test notice", async () => {
  // Mutation: send the wrong kind or channel, or drop the test-notice POST.
  noticeRows = [{ kind: "reminder", channel: "phone" }];
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  await userEvent.selectOptions(await screen.findByLabelText("Reminders channel"), "discord");
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH" && c.url === "/v1/notices/settings")?.body).toEqual({ settings: [{ kind: "reminder", channel: "discord" }] }));
  await userEvent.click(screen.getByRole("button", { name: "Send test notice" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/v1/notices/test")).toBe(true));
});

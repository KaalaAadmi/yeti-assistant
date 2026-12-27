import type { Body } from "@yeti/api-client";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import type { LiveEvent } from "@/api/events";

import { Shell } from "./Shell";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

// The socket is replaced by a function the test can call, so an event arrives when it says so.
const handlers = new Set<(e: LiveEvent) => void>();
const push = (e: LiveEvent) => handlers.forEach((h) => h(e));
vi.mock("@/api/events", async (original) => ({
  ...(await original<typeof import("@/api/events")>()),
  watchEvents: (_role: string, on: (e: LiveEvent) => void) => {
    handlers.add(on);
    return () => void handlers.delete(on);
  },
}));

const USERS: S["DevUser"][] = [
  { id: "1", display_name: "Arnav", role: "owner" },
  { id: "3", display_name: "Marco", role: "flatmate" },
];
const REMINDER: S["ReminderOut"] = { id: "r1", text: "call the plumber", status: "delivered", due_at: "2030-01-01T09:00:00Z", repeats: false, place: null, event: null, for_house: false, mine: true, created_by_you: true, delivered_at: "2030-01-01T09:00:01Z" };
const WAITING: S["ReminderOut"] = { ...REMINDER, id: "r2", text: "bins out", status: "scheduled", delivered_at: null };
const LIST: S["ListOut"] = { id: "l1", name: "Shopping", shared: true, items: [{ id: "i1", text: "oat milk", done: false }] };
const GONE: S["RemovedPerson"] = { id: "p9", display_name: "Sam", role: "flatmate", removed_at: "2030-01-01T00:00:00Z", deletes_at: "2030-01-08T00:00:00Z" };

type Call = { url: string; method: string; body: unknown };
let calls: Call[];
let reminders: S["ReminderOut"][];

async function respond(request: Request): Promise<Response> {
  const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const { pathname } = new URL(request.url);
  const m = request.method;
  if (pathname === "/v1/auth/config") return json({ dev_login: true, issuer: null, client_id: null });
  if (pathname === "/v1/dev/users") return json(USERS);
  if (pathname === "/v1/reminders" && m === "GET") return json(reminders);
  if (pathname === "/v1/reminders" && m === "POST") return json(WAITING, 201);
  if (pathname.startsWith("/v1/reminders/")) return json(REMINDER);
  if (pathname === "/v1/lists") return json([LIST]);
  if (pathname === "/v1/lists/l1/items") return json({ added: true } satisfies S["Added"], 201);
  if (pathname === "/v1/lists/items/i1") return json({ done: true } satisfies S["Ticked"]);
  if (pathname.startsWith("/v1/office-days/")) return json({ day: "2026-11-20", planned: "home", actual: null } satisfies S["OfficeDayOut"]);
  if (pathname === "/v1/people") return json([]);
  if (pathname === "/v1/people/invites") return json([]);
  if (pathname === "/v1/people/removed") return json([GONE]);
  if (pathname === "/v1/people/discord-blocks") return json([]);
  if (pathname === "/v1/people/p9/restore") return json({ approval_id: "a9" } satisfies S["Asked"]);
  return json({}, 404);
}

beforeEach(() => {
  calls = [];
  reminders = [REMINDER, WAITING];
  window.sessionStorage.clear();
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const text = await request.clone().text();
    calls.push({ url: new URL(request.url).pathname, method: request.method, body: text ? JSON.parse(text) : undefined });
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

test("a reminder that goes off shows a toast on any page, and Snooze and Done act on it", async () => {
  await signInAs(/Marco/);
  await screen.findByLabelText("Message");
  act(() => push({ type: "reminder.due", reminder_id: "r1", text: "call the plumber" }));
  expect(await screen.findByText(/call the plumber/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Snooze" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ action: "snooze" }));
  expect(calls.find((c) => c.method === "PATCH")!.url).toBe("/v1/reminders/r1");
  await waitFor(() => expect(screen.queryByText(/call the plumber/)).not.toBeInTheDocument());
});

test("snoozing from a toast moves the reminder to Waiting in the open Reminders tab", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Reminders" }));
  await screen.findByText("bins out");
  reminders = [{ ...WAITING, id: "r1", text: "call the plumber", status: "snoozed" }];
  act(() => push({ type: "reminder.due", reminder_id: "r1", text: "call the plumber" }));
  await userEvent.click(await screen.findByRole("button", { name: "Snooze" }));
  expect(await screen.findByText(/snoozed/)).toBeInTheDocument();
});

test("a finished timer is dismissed, with no call to core", async () => {
  await signInAs(/Marco/);
  await screen.findByLabelText("Message");
  act(() => push({ type: "timer.done", reminder_id: "t1", text: "pasta" }));
  expect(await screen.findByText("Timer done")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByText("Timer done")).not.toBeInTheDocument();
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
});

test("a request to accept a reminder can be accepted or declined", async () => {
  await signInAs(/Marco/);
  await screen.findByLabelText("Message");
  act(() => push({ type: "reminder.requested", reminder_id: "r3", from: "Arnav" }));
  expect(await screen.findByText(/Arnav asks you to accept/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Decline" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ action: "decline" }));
});

test("Reminders shows what is waiting and what went off, and Done is a PATCH", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Reminders" }));
  expect(await screen.findByText("bins out")).toBeInTheDocument();
  await userEvent.click(await screen.findByRole("button", { name: "Done call the plumber" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PATCH")!.body).toEqual({ action: "done" }));
});

test("Lists has add, tick and delete", async () => {
  await signInAs(/Marco/);
  await userEvent.click(await screen.findByRole("button", { name: "Lists" }));
  await userEvent.type(await screen.findByLabelText("Add to Shopping"), "eggs");
  await userEvent.click(screen.getByRole("button", { name: "Add" }));
  await waitFor(() => expect(calls.find((c) => c.url === "/v1/lists/l1/items")!.body).toEqual({ text: "eggs" }));
  await userEvent.click(screen.getByRole("checkbox", { name: /oat milk/ }));
  await waitFor(() => expect(calls.find((c) => c.url === "/v1/lists/items/i1" && c.method === "PATCH")!.body).toEqual({ done: true }));
  await userEvent.click(screen.getByRole("button", { name: /delete oat milk/i }));
  await waitFor(() => expect(calls.some((c) => c.url === "/v1/lists/items/i1" && c.method === "DELETE")).toBe(true));
});

test("People lists who is waiting to be deleted, and Undo restores them", async () => {
  await signInAs(/Arnav/);
  await userEvent.click(await screen.findByRole("button", { name: "People" }));
  expect(await screen.findByText(/Sam/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Undo removing Sam" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/v1/people/p9/restore")).toBe(true));
  expect(await screen.findByText("Approve undoing Sam's removal in Approvals.")).toBeInTheDocument();
});

test("a finished media request shows a notice that is dismissed with no call to core", async () => {
  await signInAs(/Marco/);
  await screen.findByLabelText("Message");
  act(() => push({ type: "media.available", request_id: 9, kind: "movie", title: "The Matrix" }));
  expect(await screen.findByText("The Matrix is ready")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByText("The Matrix is ready")).not.toBeInTheDocument();
  expect(calls.some((c) => c.method === "PATCH")).toBe(false);
});

const body = (method: string) => calls.find((c) => c.method === method && c.url.startsWith("/v1/office-days/"));

test("the night-before question is answered with a button that plans tomorrow", async () => {
  await signInAs(/Arnav/);
  await screen.findByLabelText("Message");
  act(() => push({ type: "routine.notice", kind: "night_checkin", day: "2026-11-20", text: "Office or home tomorrow, sir?", buttons: [{ label: "Office", value: "office" }, { label: "Home", value: "home" }] }));
  expect(await screen.findByText(/Office or home tomorrow/)).toBeInTheDocument();
  await userEvent.click(within(screen.getByLabelText("Reminders and notices")).getByRole("button", { name: "Home" }));
  await waitFor(() => expect(body("PUT")).toBeTruthy());
  expect(body("PUT")!.url).toBe("/v1/office-days/2026-11-20");
  expect(body("PUT")!.body).toEqual({ planned: "home" });
});

test("the 19:00 question records what happened, not a plan", async () => {
  await signInAs(/Arnav/);
  await screen.findByLabelText("Message");
  act(() => push({ type: "routine.notice", kind: "evening_check", day: "2026-11-20", text: "Office today, sir?", buttons: [{ label: "Off", value: "off" }] }));
  await userEvent.click(await screen.findByRole("button", { name: "Off" }));
  await waitFor(() => expect(body("PUT")).toBeTruthy());
  expect(body("PUT")!.body).toEqual({ actual: "off" });
});

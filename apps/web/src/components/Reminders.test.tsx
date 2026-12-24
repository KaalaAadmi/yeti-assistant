import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Reminders } from "./Reminders";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("@/api/events", () => ({ watchEvents: () => () => undefined }));

const base: Omit<S["ReminderOut"], "id" | "text"> = { repeats: false, place: null, event: null, for_house: false, mine: true, created_by_you: true, status: "scheduled", delivered_at: null, due_at: "2030-01-01T20:00:00" };
const ROWS: S["ReminderOut"][] = [
  { ...base, id: "a", text: "Put the bins out" },
  { ...base, id: "b", text: "Water the plants", repeats: true, for_house: true },
  { ...base, id: "c", text: "Pick up the parcel", due_at: null, place: "Tesco Rialto", event: "arrive" },
  { ...base, id: "d", text: "Call the plumber", status: "delivered", delivered_at: "2030-01-01T09:00:00" },
];
const TIMERS: S["TimerOut"][] = [{ id: "t1", label: "Pasta", seconds: 600, due_at: new Date(Date.now() + 402_000).toISOString() }];

let calls: { url: string; method: string; body: unknown }[];
let timers: S["TimerOut"][];

beforeEach(() => {
  calls = [];
  timers = TIMERS;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const text = await r.clone().text();
    const url = new URL(r.url).pathname;
    calls.push({ url, method: r.method, body: text ? JSON.parse(text) : undefined });
    const json = (b: Body, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
    if (url === "/v1/timers" && r.method === "GET") return json(timers);
    if (url === "/v1/reminders" && r.method === "GET") return json(ROWS);
    if (r.method === "POST") return json(ROWS[0], 201);
    return json(ROWS[0]);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { role: "owner", name: "Arnav" };

test("reminders are grouped as Today, Repeating and Places, and a place shows its event", async () => {
  render(<Reminders me={me} />);
  await screen.findByText("Put the bins out");
  const names = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(names).toEqual(["Today", "Repeating", "Places", "Went off"]);
  const parcel = screen.getByText("Pick up the parcel").closest(".row") as HTMLElement;
  expect(within(parcel).getByText("Arrive · Tesco Rialto")).toBeInTheDocument();
  const plants = screen.getByText("Water the plants").closest(".row") as HTMLElement;
  expect(within(plants).getByText("Shared")).toBeInTheDocument();
  expect(within(plants).getByText("Repeats")).toBeInTheDocument();
});

test("a running timer shows what is left and Cancel timer is a DELETE", async () => {
  render(<Reminders me={me} />);
  const clock = await screen.findByText(/^0[67]:\d\d$/);
  expect(clock).toBeInTheDocument();
  expect(screen.getByText("of 10:00")).toBeInTheDocument();
  expect(screen.getByRole("progressbar", { name: "Pasta progress" })).toHaveAttribute("aria-valuemax", "600");
  await userEvent.click(screen.getByRole("button", { name: "Cancel timer Pasta" }));
  await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/v1/timers/t1")).toBe(true));
});

test("with no timers there is no Timers card", async () => {
  timers = [];
  render(<Reminders me={me} />);
  await screen.findByText("Put the bins out");
  expect(screen.queryByText("Timers")).not.toBeInTheDocument();
});

test("New reminder opens the form, and adding posts the text and the time", async () => {
  render(<Reminders me={me} />);
  await screen.findByText("Put the bins out");
  expect(screen.queryByLabelText("Reminder")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /New reminder/ }));
  await userEvent.type(screen.getByLabelText("Reminder"), "milk");
  await userEvent.type(screen.getByLabelText("When"), "2030-01-02T08:00");
  await userEvent.click(screen.getByRole("button", { name: "Add reminder" }));
  await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ text: "milk", when: "2030-01-02T08:00" }));
  await waitFor(() => expect(screen.queryByLabelText("Reminder")).not.toBeInTheDocument());
});

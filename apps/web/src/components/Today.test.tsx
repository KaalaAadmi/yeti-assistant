import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import type { components } from "@yeti/api-client";
import { dublinDay } from "@yeti/api-client";
import { TodayScreen } from "./Today";

type Today = components["schemas"]["TodayOut"];

vi.mock("@/api/events", () => ({ watchEvents: () => () => undefined }));

const LUAS = { mode: "luas", route: "Red", board: "08:30", alight: "08:44", live: true } satisfies components["schemas"]["Leg"];
const BUS = { mode: "bus", route: "39A", board: "08:50", alight: "09:02", live: false } satisfies components["schemas"]["Leg"];
const TODAY: Today = {
  leave_by: "08:24",
  brief: {
    text: "Rain from five.", how: "template", fake: true, leave_by: "08:24", ask: "",
    weather: { at: "07:00", temp: 9, summary: "Light rain", low: 7, high: 14, rain_mm: 2.4, warning: "", fake: true },
    legs: [LUAS, BUS],
    running_late: null,
  },
  office_week: {
    week_start: "2026-10-12",
    done: 2,
    target: 3,
    days: [
      { day: "2026-10-12", planned: "office", actual: "office" },
      { day: "2026-10-13", planned: "office", actual: "office" },
      { day: "2026-10-14", planned: "office", actual: null },
    ],
  },
  reminders: ["Call dentist"],
  shopping_open: 2,
};
const LATE: Today = {
  ...TODAY,
  brief: {
    text: null, fake: false, leave_by: "", ask: "", legs: [],
    running_late: { text: "Go in anyway, or work from home?", arrive: "09:12", next: BUS, choices: [{ label: "Go in", value: "office" }, { label: "Work from home", value: "home" }] },
  },
};

let calls: { url: string; method: string; body: unknown }[];
let today: Today;

beforeEach(() => {
  calls = [];
  today = TODAY;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const text = await request.clone().text();
    calls.push({ url: new URL(request.url).pathname, method: request.method, body: text ? JSON.parse(text) : undefined });
    const json = (b: Body) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
    return /\/v1\/today(\/brief)?$/.test(request.url) ? json(today) : json({ day: "x", planned: "home", actual: null });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("Today shows the weather, commute, office week and brief as cards", async () => {
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  expect(await screen.findByText("Leave by 08:24")).toBeInTheDocument();
  expect(screen.getByRole("heading", { level: 1 }).textContent).toMatch(/^Good (morning|afternoon|evening), Arnav$/);
  expect(screen.getByText("9° · Light rain at 07:00")).toBeInTheDocument();
  expect(screen.getByText("High 14° · Low 7° · rain expected (demo data)")).toBeInTheDocument();
  expect(screen.getByText("Luas Red · 08:30 → 08:44")).toBeInTheDocument();
  expect(screen.getByText("Bus 39A · 08:50 → 09:02 (timetable)")).toBeInTheDocument();
  expect(screen.getByText("Rain from five.")).toBeInTheDocument();
  expect(screen.getByText("Shopping list: 2 open")).toBeInTheDocument();
  expect(screen.getByText("Reminder: Call dentist")).toBeInTheDocument();
});

test("the office week ticks the days spent in the office and counts them", async () => {
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  expect(await screen.findByText("Office days this week: 2 of 3")).toBeInTheDocument();
  const days = within(screen.getByRole("list", { name: "Office days" })).getAllByRole("listitem");
  expect(days).toHaveLength(3);
  expect(days.filter((d) => /in the office/.test(d.getAttribute("aria-label") ?? ""))).toHaveLength(2);
});

test("with no brief the button asks for one, and with no week days the card still renders", async () => {
  today = { ...TODAY, leave_by: null, brief: null, office_week: { week_start: "2026-10-12", done: 0, target: 0, days: [] } };
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  expect(await screen.findByText("No brief yet today.")).toBeInTheDocument();
  expect(screen.getByText("No commute today.")).toBeInTheDocument();
  expect(screen.getByText("Office days this week: 0 of 0")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Brief me" }));
  await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/v1/today/brief")).toBe(true));
});

test("the Tonight card plans tomorrow with a PUT", async () => {
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  await userEvent.click(await screen.findByRole("button", { name: "Home" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")).toBeTruthy());
  const put = calls.find((c) => c.method === "PUT")!;
  expect(put.url).toBe(`/v1/office-days/${dublinDay(1)}`);
  expect(put.body).toEqual({ planned: "home" });
  expect(screen.getByRole("button", { name: "Home" })).toHaveAttribute("aria-pressed", "true");
});

test("running late shows before there is a brief, and Go in plans today", async () => {
  today = LATE;
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  expect(await screen.findByText("Go in anyway, or work from home?")).toBeInTheDocument();
  expect(screen.getByText("Next bus that works: Bus 39A · 08:50 → 09:02 (timetable)")).toBeInTheDocument();
  expect(screen.getByText("You'd arrive 09:12")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Brief me" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Go in" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")).toEqual({ url: `/v1/office-days/${dublinDay()}`, method: "PUT", body: { planned: "office" } }));
});

test("today can be marked as a day off", async () => {
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  await userEvent.click(await screen.findByRole("button", { name: "Mark today a day off" }));
  await waitFor(() => expect(calls.find((c) => c.method === "PUT")).toEqual({ url: `/v1/office-days/${dublinDay()}`, method: "PUT", body: { planned: "off", actual: "off" } }));
});

test("a running-late card from fake times says so", async () => {
  today = { ...LATE, brief: { ...LATE.brief!, fake: true } };
  render(<TodayScreen me={{ role: "owner", name: "Arnav" }} />);
  const card = await screen.findByRole("region", { name: "Running late" });
  expect(within(card).getByText("(demo data)")).toBeInTheDocument();
});

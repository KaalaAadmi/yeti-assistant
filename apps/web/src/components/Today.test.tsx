import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { TodayScreen } from "./Today";

vi.mock("@/api/events", () => ({ watchEvents: () => () => undefined }));

const TODAY = {
  leave_by: "08:24",
  brief: { text: "Rain from five.", weather: "9° · Light rain", weather_sub: "Feels like 6°", legs: ["Luas Red to Abbey St"], running_late: false },
  office_week: {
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

let calls: { url: string; method: string; body: unknown }[];
let today: unknown;

beforeEach(() => {
  calls = [];
  today = TODAY;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const text = await request.clone().text();
    calls.push({ url: new URL(request.url).pathname, method: request.method, body: text ? JSON.parse(text) : undefined });
    const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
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
  expect(screen.getByText("9° · Light rain")).toBeInTheDocument();
  expect(screen.getByText("Luas Red to Abbey St")).toBeInTheDocument();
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
  today = { ...TODAY, leave_by: null, brief: null, office_week: {} };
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
  const t = new Date();
  t.setDate(t.getDate() + 1);
  expect(put.url).toBe(`/v1/office-days/${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`);
  expect(put.body).toEqual({ planned: "home" });
  expect(screen.getByRole("button", { name: "Home" })).toHaveAttribute("aria-pressed", "true");
});

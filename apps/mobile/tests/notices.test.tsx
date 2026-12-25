import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { AccessibilityInfo, AppState, StyleSheet } from "react-native";
import type { LiveEvent } from "@yeti/api-client";

import { InAppNotices } from "../src/InAppNotices";

const mockCalls: { method: string; url: string; body: unknown }[] = [];
let mockOk = true;
let mockEmit: (e: LiveEvent) => void;
const mockChanged = jest.fn();
let mockMe = { role: "owner", name: "Arnav" };
const mockPush = jest.fn();

let mockInsets = 0;
jest.mock("react-native-safe-area-context", () => ({ useSafeAreaInsets: () => ({ top: mockInsets, bottom: 0, left: 0, right: 0 }) }));
jest.mock("expo-router", () => ({ useRouter: () => ({ push: mockPush }) }));
jest.mock("../src/live", () => ({ useLive: () => ({ changed: mockChanged, on: (f: (e: LiveEvent) => void) => ((mockEmit = f), () => {}) }) }));
jest.mock("../src/session", () => {
  const call = (method: string) => async (url: string, init: { params: { path: Record<string, string> }; body?: unknown }) => {
    mockCalls.push({ method, url: url.replace(/\{(\w+)\}/g, (_, k) => init.params.path[k]), body: init.body });
    return { response: { ok: mockOk } };
  };
  const session = { api: { PATCH: call("PATCH"), PUT: call("PUT") } };
  return { useSession: () => ({ ...session, me: mockMe }) };
});

let view: Awaited<ReturnType<typeof render>>;

beforeEach(async () => {
  mockCalls.length = 0;
  mockOk = true;
  mockPush.mockClear();
  Object.defineProperty(AppState, "currentState", { value: "active", configurable: true });
  mockMe = { role: "owner", name: "Arnav" };
  mockChanged.mockClear();
  view = await render(<InAppNotices />);
});

const arrive = (e: LiveEvent) => act(async () => mockEmit(e));
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));

test.each([
  ["Done", "done"],
  ["Snooze", "snooze"],
])("a reminder that goes off offers %s", async (label, action) => {
  await arrive({ type: "reminder.due", reminder_id: "r1", text: "Put the bins out" });
  expect(screen.getByText("Put the bins out")).toBeTruthy();
  await press(label);
  expect(mockCalls).toEqual([{ method: "PATCH", url: "/v1/reminders/r1", body: { action } }]);
  expect(screen.queryByText("Put the bins out")).toBeNull();
});

test("a finished timer can only be dismissed", async () => {
  await arrive({ type: "timer.done", reminder_id: "t1", text: "Pasta" });
  expect(screen.getByText("Timer done")).toBeTruthy();
  await press("Dismiss");
  expect(screen.queryByText("Pasta")).toBeNull();
  expect(mockCalls).toEqual([]);
});

test.each([
  ["Accept", "accept"],
  ["Decline", "decline"],
])("a reminder someone asks you to take offers %s", async (label, action) => {
  await arrive({ type: "reminder.requested", reminder_id: "r2", from: "Priya" });
  expect(screen.getByText("Priya asks you to accept a reminder")).toBeTruthy();
  await press(label);
  expect(mockCalls).toEqual([{ method: "PATCH", url: "/v1/reminders/r2", body: { action } }]);
});

test("media that is ready says so", async () => {
  await arrive({ type: "media.available", request_id: 4, kind: "movie", title: "Dune" });
  expect(screen.getByText("Dune is ready")).toBeTruthy();
});

test.each([
  ["running_late", "planned"],
  ["evening_check", "actual"],
])("a %s notice saves the choice as %s", async (kind, field) => {
  await arrive({ type: "routine.notice", kind, day: "2026-12-28", text: "Home today?", buttons: [{ label: "Work from home", value: "home" }] });
  await press("Work from home");
  expect(mockCalls).toEqual([{ method: "PUT", url: "/v1/office-days/2026-12-28", body: { [field]: "home" } }]);
  expect(screen.queryByText("Home today?")).toBeNull();
});

test("an approval opens Approvals, and goes once decided", async () => {
  await arrive({ type: "approval.created", approval_id: "a1", summary: "Lock the front door" });
  await press("View approval");
  expect(mockPush).toHaveBeenCalledWith("/approvals");
  await arrive({ type: "approval.created", approval_id: "a2", summary: "Email the landlord" });
  await arrive({ type: "approval.decided", approval_id: "a2" });
  expect(screen.queryByText("Email the landlord")).toBeNull();
});

test("a refused button keeps the notice and says so", async () => {
  mockOk = false;
  await arrive({ type: "reminder.due", reminder_id: "r1", text: "Put the bins out" });
  await press("Done");
  expect(screen.getByText("Put the bins out")).toBeTruthy();
  expect(screen.getByText("That didn’t work. Please try again.")).toBeTruthy();
});

test("nothing is shown twice: an event while the app is away is the system's to show", async () => {
  Object.defineProperty(AppState, "currentState", { value: "background", configurable: true });
  await arrive({ type: "reminder.due", reminder_id: "r1", text: "Put the bins out" });
  expect(screen.queryByText("Put the bins out")).toBeNull();
});

test("an answered notice tells the screens to read again", async () => {
  await arrive({ type: "reminder.due", reminder_id: "r1", text: "Put the bins out" });
  await press("Done");
  expect(mockChanged).toHaveBeenCalled();
});

test("one person's notices are gone when another signs in", async () => {
  await arrive({ type: "reminder.due", reminder_id: "r1", text: "Put the bins out" });
  mockMe = { role: "flatmate", name: "Marco" };
  await view.rerender(<InAppNotices />);
  expect(screen.queryByText("Put the bins out")).toBeNull();
});

test("Control Centre over the app is still the app: the system shows no banner then", async () => {
  Object.defineProperty(AppState, "currentState", { value: "inactive", configurable: true });
  await arrive({ type: "reminder.due", reminder_id: "r1", text: "Put the bins out" });
  expect(screen.getByText("Put the bins out")).toBeTruthy();
});

test("a fourth notice is not hidden, and each is read out", async () => {
  const said = jest.spyOn(AccessibilityInfo, "announceForAccessibility");
  for (const n of [1, 2, 3, 4]) await arrive({ type: "timer.done", reminder_id: `t${n}`, text: `Timer ${n}` });
  expect(screen.getByText("Timer 4")).toBeTruthy();
  expect(said).toHaveBeenCalledWith("Timer done: Timer 4");
});

test("a notice sits below the Dynamic Island, not over the clock", async () => {
  mockInsets = 59;
  await arrive({ type: "timer.done", text: "Tea" } as LiveEvent);
  const box = screen.getByTestId("notices");
  expect(StyleSheet.flatten(box.props.style).top).toBeGreaterThanOrEqual(59);
});

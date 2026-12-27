// What the phone does when core refuses a write, and the Reminders screen's own gaps.
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { router } from "expo-router";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";
import { type components, dublinDay, type LiveEvent } from "@yeti/api-client";

import { fakeCore, json, refusal } from "./fakeCore";

type S = components["schemas"];

let mockEmit: (e: LiveEvent) => void = () => {};
jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: (f: (e: LiveEvent) => void) => ((mockEmit = f), () => {}) }),
}));
jest.mock("react-native-gesture-handler/ReanimatedSwipeable", () => {
  const React = require("react");
  const { View } = require("react-native");
  return {
    __esModule: true,
    default: React.forwardRef((p: { children: React.ReactNode; onSwipeableOpen: unknown }, ref: React.Ref<unknown>) => {
      React.useImperativeHandle(ref, () => ({ close: () => undefined }));
      return <View testID="swipe-row" onSwipeableOpen={p.onSwipeableOpen}>{p.children}</View>;
    }),
  };
});

const original = global.fetch;
afterEach(() => {
  global.fetch = original;
});
beforeEach(() => (SecureStore as unknown as { __store: Map<string, string> }).__store.clear());

async function start(routes: Parameters<typeof fakeCore>[0], url: string) {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav Bhattacharya" }));
  const core = fakeCore({ "GET /v1/approvals": () => json([]), "GET /v1/discord/link-requests": () => json([]), ...routes });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
  return core;
}
const writes = (core: ReturnType<typeof fakeCore>) => core.calls.filter((c) => c.method !== "GET").map((c) => [c.method, c.path, c.body]);

const reminder = (over: Partial<S["ReminderOut"]> = {}): S["ReminderOut"] => ({
  id: "r1", text: "Bins out", status: "scheduled", due_at: "2026-10-14T17:00:00Z", repeats: false, place: null, event: null,
  delivered_at: null, mine: true, created_by_you: true, for_house: false, ...over,
});
const reminders = (rows: S["ReminderOut"][]) => ({ "GET /v1/reminders": () => json(rows), "GET /v1/timers": () => json([]) });

describe("Reminders", () => {
  const fill = async (day: string, time: string) => {
    await fireEvent.press(await screen.findByRole("button", { name: "New reminder" }));
    await fireEvent.changeText(screen.getByLabelText("Reminder text"), "Call mum");
    await fireEvent.changeText(screen.getByLabelText("Day"), day);
    await fireEvent.changeText(screen.getByLabelText("Time"), time);
    await fireEvent.press(screen.getByRole("button", { name: "Add" }));
  };

  test("a new one is sent with its Dublin day and time", async () => {
    const core = await start({ ...reminders([]), "POST /v1/reminders": () => json(reminder(), 201) }, "/reminders");
    await fireEvent.press(await screen.findByRole("button", { name: "New reminder" }));
    expect(screen.getByLabelText("Day").props.value).toBe(dublinDay());
    await fireEvent.press(screen.getByRole("button", { name: "New reminder" }));
    await fill("2026-10-15", "18:00");
    await waitFor(() => expect(writes(core)).toEqual([["POST", "/v1/reminders", { text: "Call mum", when: "2026-10-15T18:00" }]]));
  });

  test("a refused one says why and keeps what was typed", async () => {
    await start({ ...reminders([]), "POST /v1/reminders": () => refusal("That time has passed.", 400) }, "/reminders");
    await fill("2026-10-15", "08:00");
    expect(await screen.findByText("That time has passed.")).toBeTruthy();
    expect(screen.getByLabelText("Reminder text").props.value).toBe("Call mum");
  });

  test("one that went off can be snoozed, and shows when it went off", async () => {
    const went = reminder({ status: "delivered", delivered_at: "2026-10-14T17:05:00Z" });
    const core = await start({ ...reminders([went]), "PATCH /v1/reminders/:id": () => json(went) }, "/reminders");
    await fireEvent.press(await screen.findByRole("button", { name: "Snooze Bins out" }));
    await waitFor(() => expect(writes(core)).toEqual([["PATCH", "/v1/reminders/r1", { action: "snooze" }]]));
    expect(screen.getByText(/Went off /)).toBeTruthy();
  });

  test("the list reloads when a reminder goes off", async () => {
    const rows: S["ReminderOut"][] = [];
    await start(reminders(rows), "/reminders");
    await screen.findByText("Nothing is waiting.");
    rows.push(reminder({ status: "delivered" }));
    await act(async () => mockEmit({ type: "reminder.due", reminder_id: "r1", text: "Bins out" }));
    expect(await screen.findByText("Bins out")).toBeTruthy();
  });

  test.each([
    ["Bins out", "checkbox", "PATCH /v1/reminders/:id"],
    ["Cancel Bins out", "button", "DELETE /v1/reminders/:id"],
  ] as const)("a refused %s says so", async (name, role, route) => {
    await start({ ...reminders([reminder()]), [route]: () => refusal("That is not yours.", 403) }, "/reminders");
    await fireEvent.press(await screen.findByRole(role, { name }));
    expect(await screen.findByText("That is not yours.")).toBeTruthy();
  });
});

const LIST: S["ListOut"] = { id: "l1", name: "Shopping", shared: true, place: null, items: [{ id: "i1", text: "Milk", done: false }] };

describe("Lists and Media", () => {
  test("removing from a shared list says it is waiting for approval", async () => {
    await start({ "GET /v1/lists": () => json([LIST]), "DELETE /v1/lists/items/:id": () => json({ deleted: false, waiting_approval: true }) }, "/lists");
    await screen.findByText("Milk");
    await act(async () => screen.getByTestId("swipe-row").props.onSwipeableOpen("left"));
    expect(await screen.findByText("Asked for approval to remove that item from the shared list.")).toBeTruthy();
  });

  test("a refused item says why and keeps what was typed", async () => {
    await start({ "GET /v1/lists": () => json([LIST]), "POST /v1/lists/:id/items": () => refusal("That list is full.", 400) }, "/lists");
    const box = await screen.findByLabelText("Add an item");
    await fireEvent.changeText(box, "Eggs");
    await fireEvent(box, "submitEditing");
    expect(await screen.findByText("That list is full.")).toBeTruthy();
    expect(screen.getByLabelText("Add an item").props.value).toBe("Eggs");
  });

  test("a refused media request is not reported as requested", async () => {
    const found: S["MediaSearch"] = { results: [{ ref: "m1", kind: "movie", title: "Heat", display: "Heat (1995)", subtitle: "", overview: "", image: null, in_library: false, year: 1995 }] };
    await start(
      {
        "GET /v1/media/requests": () => json({ fake: true, requests: [] }),
        "GET /v1/media/downloads": () => json({ fake: true, downloads: [] }),
        "GET /v1/media/space": () => refusal("Owner only.", 403),
        "GET /v1/media/search": () => json(found),
        "POST /v1/media/requests": () => refusal("Requests are switched off here.", 403),
      },
      "/media",
    );
    const box = await screen.findByLabelText("Search films and shows");
    await fireEvent.changeText(box, "Heat");
    await fireEvent(box, "submitEditing");
    await fireEvent.press(await screen.findByRole("button", { name: "Request" }));
    expect(await screen.findByText("Requests are switched off here.")).toBeTruthy();
    expect(screen.queryByText("Requested Heat.")).toBeNull();
  });
});

// The screens are hidden tabs that stay mounted, so each has to read again when it is opened.
describe("Coming back to a screen", () => {
  const NOTE: S["NoteOut"] = { id: "n1", title: "Gift ideas", body: "A film camera.", scope: "personal", mine: true, can_delete: true, created_at: "2026-10-01T10:00:00Z", updated_at: "2026-10-01T10:00:00Z" };

  test("shows what was saved in between", async () => {
    const notes: S["NoteOut"][] = [];
    await start({ "GET /v1/notes": () => json(notes) }, "/notes");
    await screen.findByRole("button", { name: "New note" });
    await act(async () => router.push("/more"));
    notes.push(NOTE);
    await act(async () => router.push("/notes"));
    expect(await screen.findByText("Gift ideas")).toBeTruthy();
  });

  test("a new note starts empty after another was open", async () => {
    await start({ "GET /v1/notes": () => json([NOTE]), "GET /v1/notes/:id": () => json(NOTE) }, "/notes");
    await fireEvent.press(await screen.findByRole("button", { name: "Gift ideas" }));
    await waitFor(() => expect(screen.getByLabelText("Note content").props.value).toBe("A film camera."));
    await fireEvent.press(screen.getByRole("button", { name: "Back to Notes" }));
    await fireEvent.press(await screen.findByRole("button", { name: "New note" }));
    expect(screen.getByLabelText("Note content").props.value).toBe("");
    expect(screen.getByLabelText("Note title").props.value).toBe("");
  });
});

describe("Fields the web shows and the phone does too", () => {
  test("History: the channel, the reply and every tool call", async () => {
    const call = (tool: string, result: string): S["ToolCallRecord"] => ({
      server: "home", tool, risk: "write", result, output_summary: "", approval_id: null, approval_status: null, duration_ms: 1, created_at: "2026-10-14T10:00:00Z",
    });
    const entry: S["HistoryEntry"] = {
      id: "t1", user_id: "1", user_name: "Arnav", channel: "discord", input_text: "Lights off", reply_text: "Both are off now.",
      status: "ok", data_class: "personal", masked: false, used_fake_data: false, created_at: "2026-10-14T10:00:00Z",
      tool_calls: [call("turn_off", "ok"), call("get_state", "ok")],
    };
    await start({ "GET /v1/history": () => json([entry]) }, "/history");
    expect(await screen.findByText("Both are off now.")).toBeTruthy();
    expect(screen.getByText(/Discord/)).toBeTruthy();
    expect(screen.getByText("home.turn_off (write): ok")).toBeTruthy();
    expect(screen.getByText("home.get_state (write): ok")).toBeTruthy();
  });

  test("Today: how much is on the shopping list", async () => {
    const today: S["TodayOut"] = { brief: null, leave_by: null, outfit: null, reminders: [], shopping_open: 3, office_week: { week_start: "2026-10-12", days: [], done: 0, target: 3 } };
    await start({ "GET /v1/today": () => json(today) }, "/today");
    expect(await screen.findByText("Shopping list: 3 open")).toBeTruthy();
  });

  test("Media: demo data says so", async () => {
    await start({ "GET /v1/media/requests": () => json({ fake: true, requests: [] }), "GET /v1/media/downloads": () => json({ fake: true, downloads: [] }), "GET /v1/media/space": () => refusal("no", 403) }, "/media");
    expect(await screen.findByText("(demo data)")).toBeTruthy();
  });
});

describe("What the web can send and the phone can too", () => {
  const media = {
    "GET /v1/media/requests": () => json({ fake: false, requests: [] }),
    "GET /v1/media/downloads": () => json({ fake: false, downloads: [] }),
    "GET /v1/media/space": () => refusal("no", 403),
  };

  test("Media: every kind can be searched, and a book asks its format", async () => {
    const book: S["MediaResult"] = { ref: "b1", kind: "book", title: "Dune", display: "Dune (Herbert)", subtitle: "", overview: "", image: null, in_library: false, year: 1965 };
    const core = await start(
      { ...media, "GET /v1/media/search": () => json({ results: [book] } satisfies S["MediaSearch"]), "POST /v1/media/requests": () => json({ fake: false, request: { id: 1, kind: "book", status: "requested", title: "Dune" } } satisfies S["MediaRequested"], 201) },
      "/media",
    );
    await fireEvent.press(await screen.findByRole("button", { name: "Book" }));
    const box = screen.getByLabelText("Search films and shows");
    await fireEvent.changeText(box, "Dune");
    await fireEvent(box, "submitEditing");
    await fireEvent.press(await screen.findByRole("button", { name: "Request" }));
    await fireEvent.press(await screen.findByRole("button", { name: "Audiobook" }));
    await waitFor(() => expect(writes(core)).toEqual([["POST", "/v1/media/requests", { kind: "book", ref: "b1", query: "Dune", format: "audiobook" }]]));
  });

  test("People: an existing person's approval grants can be changed", async () => {
    const marco: S["PersonOut"] = { id: "2", display_name: "Marco", role: "flatmate", grants: ["shared_lists"], version: "v1", discord_linked: false, discord_name: null, email: null };
    const core = await start(
      { "GET /v1/people": () => json([marco]), "GET /v1/devices": () => json([]), "PATCH /v1/people/:id": () => json({ approval_id: "a1" }, 202) },
      "/person-detail?id=2",
    );
    await fireEvent.press(await screen.findByRole("button", { name: "Can approve Calendar" }));
    await waitFor(() => expect(writes(core)).toEqual([["PATCH", "/v1/people/2", { grants: ["shared_calendar", "shared_lists"], version: "v1" }]]));
    expect(await screen.findByText("Approve the change for Marco in Approvals.")).toBeTruthy();
  });
});

describe("What the Ponytail review found", () => {
  const media = {
    "GET /v1/media/requests": () => json({ fake: false, requests: [] }),
    "GET /v1/media/downloads": () => json({ fake: false, downloads: [] }),
    "GET /v1/media/space": () => refusal("no", 403),
  };
  const film: S["MediaResult"] = { ref: "f1", kind: "movie", title: "Dune", display: "Dune (2021)", subtitle: "", overview: "", image: null, in_library: false, year: 2021 };
  const search = async (words: string) => {
    const box = await screen.findByLabelText("Search films and shows");
    await fireEvent.changeText(box, words);
    await fireEvent(box, "submitEditing");
  };

  test("Media: results say which is which, a refused search says why, and the searched words are sent", async () => {
    let down = false;
    const core = await start(
      {
        ...media,
        "GET /v1/media/search": () => (down ? refusal("Sherpa is down.", 502) : json({ results: [film] } satisfies S["MediaSearch"])),
        "POST /v1/media/requests": () => json({ fake: false, request: { id: 1, kind: "movie", status: "requested", title: "Dune" } } satisfies S["MediaRequested"], 201),
      },
      "/media",
    );
    await search("dune");
    expect(await screen.findByText("Dune (2021)")).toBeTruthy();
    await fireEvent.changeText(screen.getByLabelText("Search films and shows"), "something else");
    await fireEvent.press(screen.getByRole("button", { name: "Request" }));
    await waitFor(() => expect(writes(core)).toEqual([["POST", "/v1/media/requests", { kind: "movie", ref: "f1", query: "dune" }]]));

    await search("dune");
    await screen.findByText("Dune (2021)");
    down = true;
    await search("dune");
    expect(await screen.findByText("Sherpa is down.")).toBeTruthy();
    expect(screen.queryByText("Dune (2021)")).toBeNull();
  });
});

test("Reminders: a second tap while the first is on its way makes no second reminder", async () => {
  let answer = (_: Response) => {};
  const core = await start(
    { "GET /v1/reminders": () => json([]), "GET /v1/timers": () => json([]), "POST /v1/reminders": () => new Promise<Response>((done) => (answer = done)) },
    "/reminders",
  );
  await fireEvent.press(await screen.findByRole("button", { name: "New reminder" }));
  await fireEvent.changeText(screen.getByLabelText("Reminder text"), "Call mum");
  await fireEvent.changeText(screen.getByLabelText("Time"), "18:00");
  await fireEvent.press(screen.getByRole("button", { name: "Add" }));
  await fireEvent.press(screen.getByRole("button", { name: "Add" }));
  expect(writes(core)).toHaveLength(1);
  await act(async () => answer(refusal("no", 400)));
});

test("Today reads again when the live connection comes back", async () => {
  const core = await start({ "GET /v1/today": () => json({ brief: null, leave_by: "", office_week: { week_start: "2026-12-21", done: 0, target: 3, days: [] }, reminders: [], shopping_open: 0 }) }, "/today");
  await waitFor(() => expect(core.calls.filter((c) => c.path === "/v1/today")).toHaveLength(1));
  await act(async () => mockEmit({ type: "ready" }));
  await waitFor(() => expect(core.calls.filter((c) => c.path === "/v1/today")).toHaveLength(2));
});

test("Lists: Enter adds what the keyboard holds, even if the screen has not caught up", async () => {
  const core = await start(
    { "GET /v1/lists": () => json([{ id: "g", name: "Groceries", shared: true, items: [] }]), "POST /v1/lists/:id/items": () => json({ id: "i1", text: "Eggs 12", done: false }, 201) },
    "/lists",
  );
  const box = await screen.findByLabelText("Add an item");
  await fireEvent.changeText(box, "Eggs ");
  await fireEvent(box, "submitEditing", { nativeEvent: { text: "Eggs 12" } });
  await waitFor(() => expect(writes(core)).toEqual([["POST", "/v1/lists/g/items", { text: "Eggs 12" }]]));
});

test("Notes: a half-written note is still there after going to Approvals and back", async () => {
  await start({ "GET /v1/notes": () => json([]), "GET /v1/approvals": () => json([]), "GET /v1/discord/link-requests": () => json([]) }, "/notes");
  await fireEvent.press(await screen.findByRole("button", { name: "New note" }));
  await fireEvent.changeText(screen.getByLabelText("Note content"), "half written");
  await act(async () => router.push("/approvals")); // as a notice's "View approval" does
  await act(async () => router.back());
  expect(screen.getByLabelText("Note content").props.value).toBe("half written");
  // leaving with the back arrow drops it, as before
  await fireEvent.press(screen.getByRole("button", { name: "Back to Notes" }));
  await fireEvent.press(await screen.findByRole("button", { name: "New note" }));
  expect(screen.getByLabelText("Note content").props.value).toBe("");
});

describe("Low space (Q90)", () => {
  test.each([
    [100e9, false],
    [99e9, true],
  ])("%d bytes free of 1 TB warns: %s", async (free, warns) => {
    const space: S["MediaSpace"] = { total_bytes: 1e12, used_bytes: 1e12 - free, free_bytes: free, people: [], delete_first: [], fake: false };
    await start({ "GET /v1/media/requests": () => json({ fake: false, requests: [] }), "GET /v1/media/downloads": () => json({ fake: false, downloads: [] }), "GET /v1/media/space": () => json(space) }, "/media");
    await screen.findByText(/^Used .* free\.$/);
    expect(screen.queryByText(/^Running low on space: \d+ GB used, \d+ GB free\.$/) !== null).toBe(warns);
  });
});

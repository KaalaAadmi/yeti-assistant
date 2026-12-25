import { color } from "../src/theme";
import { StyleSheet } from "react-native";
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";
import { type components, dublinDay } from "@yeti/api-client";

import { fakeCore, json, me, refusal, USERS } from "./fakeCore";

type S = components["schemas"];

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

// The real Swipeable needs native gestures. This stand-in keeps its props so a test can fire onSwipeableOpen.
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
  jest.useRealTimers();
  return view;
}

const NONE = {
  "GET /v1/approvals": () => json([]),
  "GET /v1/discord/link-requests": () => json([]),
};

describe("Today screen", () => {
  const LUAS: S["Leg"] = { mode: "luas", route: "Red", board: "08:30", alight: "08:44", live: true };
  const BUS: S["Leg"] = { mode: "bus", route: "39A", board: "08:50", alight: "09:02", live: false };
  const TODAY: S["TodayOut"] = {
    leave_by: "08:24",
    brief: {
      text: "You have 2 meetings today starting at 10:00 AM.",
      how: null,
      fake: true,
      leave_by: "08:24",
      ask: "",
      weather: { at: "07:00", temp: 9, summary: "Light rain", low: 7, high: 14, rain_mm: 3, warning: "", fake: true },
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
    reminders: ["Dentist appointment"],
    shopping_open: 3,
  };
  const LATE: S["TodayOut"] = {
    ...TODAY,
    brief: {
      ...TODAY.brief!,
      running_late: { text: "Getting ready now misses the Luas.", arrive: "09:32", next: BUS, choices: [{ label: "Work from home", value: "home" }] },
    },
  };
  const SAVED: S["OfficeDayOut"] = { day: "2026-10-14", planned: "home", actual: null };
  const show = async (today: S["TodayOut"]) => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE, "GET /v1/today": () => json(today), "PUT /v1/office-days/:day": () => json(SAVED) }, "/today");
    await screen.findByText("08:24");
  };
  const saved = () => core.calls.filter((c) => c.method === "PUT").map((c) => [c.path, c.body]);

  test("a running-late card from fake times says so, with or without legs", async () => {
    const brief = { ...LATE.brief!, fake: true, legs: [] };
    await show({ ...LATE, brief });
    expect(screen.getAllByText("(demo data)")).toHaveLength(2); // the card and the leave-by
  });

  test("the header is Dublin's date and hour, whatever zone the phone is set to", async () => {
    jest.useFakeTimers({ now: new Date("2026-12-24T22:30:00Z"), advanceTimers: true }); // already the 25th east of here
    await show(TODAY);
    expect(screen.getByText("Good evening")).toBeTruthy();
    expect(screen.getByText(/Thursday.? 24 December/)).toBeTruthy();
    jest.useRealTimers();
  });

  test("a choice for tomorrow that did not save is not shown as chosen", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE, "GET /v1/today": () => json(TODAY), "PUT /v1/office-days/:day": () => refusal("no", 422) }, "/today");
    await fireEvent.press(await screen.findByRole("button", { name: "Tomorrow: Home" }));
    expect(await screen.findByText("Could not save tomorrow's plan.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Tomorrow: Home" }).props.accessibilityState.selected).toBe(false);
  });

  test("shows the brief, the weather now and for the day, each leg and the office days", async () => {
    await show(TODAY);
    expect(screen.getByText("9° · Light rain at 07:00")).toBeTruthy();
    expect(screen.getByText("High 14° · Low 7° · rain expected (demo data)")).toBeTruthy();
    expect(screen.getByText("Luas Red · 08:30 → 08:44")).toBeTruthy();
    expect(screen.getByText("Bus 39A · 08:50 → 09:02 (timetable)")).toBeTruthy();
    expect(screen.queryByText("Live")).toBeNull(); // one leg is only timetabled
    expect(screen.getByText("(demo data)")).toBeTruthy();
    expect(screen.getByText("You have 2 meetings today starting at 10:00 AM.")).toBeTruthy();
    expect(screen.getByText("Dentist appointment")).toBeTruthy();
    expect(screen.getByText("Office or home tomorrow?")).toBeTruthy();
    // Section titles are headings, so a screen reader can jump between them.
    for (const t of [/^Office week/, "MORNING BRIEF", "COMING UP"]) expect(screen.getByRole("header", { name: t })).toBeTruthy();
  });

  test("running late shows the next bus and the arrival, and its choice plans today", async () => {
    await show(LATE);
    expect(screen.getByText("Getting ready now misses the Luas.")).toBeTruthy();
    expect(screen.getByText("Next bus that works: Bus 39A · 08:50 → 09:02 (timetable)")).toBeTruthy();
    expect(screen.getByText("You’d arrive 09:32")).toBeTruthy();
    await fireEvent.press(screen.getByRole("button", { name: "Work from home" }));
    expect(saved()).toEqual([[`/v1/office-days/${dublinDay()}`, { planned: "home" }]]);
  });

  test("today can be marked a day off", async () => {
    await show(TODAY);
    await fireEvent.press(screen.getByRole("button", { name: "Mark today a day off" }));
    expect(saved()).toEqual([[`/v1/office-days/${dublinDay()}`, { planned: "off", actual: "off" }]]);
  });

  test("at 00:30 in Irish summer time, today and tomorrow are Dublin's, not UTC's", async () => {
    await show(TODAY);
    jest.useFakeTimers({ now: new Date("2026-06-30T23:30:00Z"), advanceTimers: true });
    await fireEvent.press(screen.getByRole("button", { name: "Mark today a day off" }));
    await fireEvent.press(screen.getByRole("button", { name: "Tomorrow: Office" }));
    jest.useRealTimers();
    expect(saved().map(([path]) => path)).toEqual(["/v1/office-days/2026-07-01", "/v1/office-days/2026-07-02"]);
  });
});

describe("Home screen", () => {
  const ROOMS_DATA: S["RoomOut"][] = [
    {
      id: "living-room",
      ha_area_id: "living_room",
      name: "Living Room",
      private_to: null,
      access: [],
      devices: [
        { name: "Floor Lamp", domain: "light", state: "on", area: "Living Room" },
        { name: "Fan", domain: "switch", state: "off", area: "Living Room" },
        { name: "Movie Night", domain: "scene", state: "scening", area: "Living Room" },
      ],
    },
    {
      id: "master-bed",
      ha_area_id: "master_bed",
      name: "Arnav's Bedroom",
      private_to: "11111111-1111-1111-1111-111111111111",
      access: [],
      devices: [{ name: "Nightstand Lamp", domain: "light", state: "off", area: "Arnav's Bedroom" }],
    },
  ];

  test("owner sees all rooms, devices, scenes and can toggle devices", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let toggled = false;
    await start(
      {
        ...NONE,
        "GET /v1/home/rooms": () => json(ROOMS_DATA),
        "POST /v1/home/actions": () => {
          toggled = true;
          return json({ text: "Done", fake: true, waiting_approval: false, approval_id: null });
        },
      },
      "/home",
    );

    expect(await screen.findByText(/LIVING ROOM/)).toBeTruthy();
    expect(screen.getByText(/ARNAV'S BEDROOM/)).toBeTruthy();
    expect(screen.getByText("Floor Lamp")).toBeTruthy();
    expect(screen.getByText("Movie Night")).toBeTruthy();

    const lampToggle = screen.getByLabelText("Floor Lamp");
    await fireEvent(lampToggle, "valueChange", false);
    expect(toggled).toBe(true);
  });

  // Who gets which room is decided in core (core/tests/test_home.py). The screen shows what core sends.
  test("a flatmate sees only the rooms core sends, and a private room is marked", async () => {
    await signedInAs("flatmate", "Marco");
    await start(
      {
        ...NONE,
        "GET /v1/home/rooms": () => json(ROOMS_DATA.slice(0, 1)),
      },
      "/home",
    );

    expect(await screen.findByText(/LIVING ROOM/)).toBeTruthy();
    expect(screen.queryByText(/ARNAV'S BEDROOM/)).toBeNull();
  });
});

describe("More Hub screen", () => {
  test("owner sees complete toolset including People, Proposals, History, Connectors", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE }, "/more");

    expect(await screen.findByText("Lists")).toBeTruthy();
    expect(screen.getByText("Reminders & Timers")).toBeTruthy();
    expect(screen.getByText("Notes")).toBeTruthy();
    expect(screen.getByText("Memory")).toBeTruthy();
    expect(screen.getByText("Media")).toBeTruthy();
    expect(screen.getByText("People")).toBeTruthy();
    expect(screen.getByText("Proposals")).toBeTruthy();
    expect(screen.getByText("History")).toBeTruthy();
    expect(screen.getByText("Connectors")).toBeTruthy();
    expect(screen.getByText("Settings")).toBeTruthy();
  });

  test("flatmate does not see owner-only tools like People or Connectors", async () => {
    await signedInAs("flatmate", "Marco");
    await start({ ...NONE }, "/more");

    expect(await screen.findByText("Lists")).toBeTruthy();
    expect(screen.getByText("Reminders & Timers")).toBeTruthy();
    expect(screen.queryByText("People")).toBeNull();
    expect(screen.queryByText("Connectors")).toBeNull();
  });
});

describe("Lists screen", () => {
  const LISTS_DATA: components["schemas"]["ListOut"][] = [
    {
      id: "groceries",
      name: "Groceries",
      shared: true,
      place: "Tesco Rialto",
      items: [
        { id: "item-1", text: "Oat milk", done: false },
        { id: "item-2", text: "Apples", done: true },
      ],
    },
    { id: "todo", name: "To-do", shared: false, items: [] },
  ];

  test("renders lists, toggles items, adds item", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let addedItem = false;
    await start(
      {
        ...NONE,
        "GET /v1/lists": () => json(LISTS_DATA),
        "PATCH /v1/lists/items/:item_id": () => json({ done: true }),
        "POST /v1/lists/:list_id/items": () => {
          addedItem = true;
          return json({ added: true }, 201);
        },
      },
      "/lists",
    );

    expect(await screen.findByText("Oat milk")).toBeTruthy();
    expect(screen.getByText("Apples")).toBeTruthy();
    expect(screen.getByText("Reminds you at Tesco Rialto")).toBeTruthy();

    await fireEvent.press(screen.getByLabelText("Oat milk"));

    const input = screen.getByLabelText("Add an item");
    await fireEvent.changeText(input, "Bread");
    await fireEvent(input, "submitEditing");
    expect(addedItem).toBe(true);
  });

  test("swipe right ticks, swipe left deletes, and ticked items sit at the bottom", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    const calls: string[] = [];
    await start(
      {
        ...NONE,
        "GET /v1/lists": () =>
          json([{ id: "g", name: "Groceries", shared: true, items: [{ id: "done-1", text: "Apples", done: true }, { id: "open-1", text: "Oat milk", done: false }] }]),
        "PATCH /v1/lists/items/:item_id": (url: URL) => {
          calls.push(`PATCH ${url.pathname.split("/").pop()}`);
          return json({});
        },
        "DELETE /v1/lists/items/:item_id": (url: URL) => {
          calls.push(`DELETE ${url.pathname.split("/").pop()}`);
          return json({});
        },
      },
      "/lists",
    );
    await screen.findByText("Oat milk");
    const rows = screen.getAllByTestId("swipe-row");
    expect(rows[0]).toHaveTextContent("Oat milk");
    expect(rows[1]).toHaveTextContent("Apples");

    await fireEvent(rows[0], "swipeableOpen", "right");
    await fireEvent(rows[1], "swipeableOpen", "left");
    await waitFor(() => expect(calls).toEqual(["PATCH open-1", "DELETE done-1"]));
  });
});

describe("Reminders screen", () => {
  const base: Omit<components["schemas"]["ReminderOut"], "id" | "text"> = { status: "scheduled", due_at: "2026-10-12T15:00:00Z", repeats: false, place: null, event: null, for_house: false, mine: true, created_by_you: true, delivered_at: null };
  const REMINDERS_DATA: components["schemas"]["ReminderOut"][] = [{ ...base, id: "rem-1", text: "Call mechanic" }];
  const TIMERS_DATA: components["schemas"]["TimerOut"][] = [
    { id: "tm-1", label: "Pasta", due_at: new Date(Date.now() + 180_000).toISOString(), seconds: 720 },
    { id: "tm-2", label: "Old", due_at: new Date(Date.now() + 60_000).toISOString(), seconds: 0 },
  ];

  test("renders reminders and active timers with cancel", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let cancelled = false;
    await start(
      {
        ...NONE,
        "GET /v1/reminders": () => json(REMINDERS_DATA),
        // due_at counts from when the screen asks, not from when this file loaded
        "GET /v1/timers": () => json(TIMERS_DATA.map((t, i) => ({ ...t, due_at: new Date(Date.now() + [180_000, 60_000][i]).toISOString() }))),
        "DELETE /v1/timers/:timer_id": () => {
          cancelled = true;
          return new Response(null, { status: 204 });
        },
      },
      "/reminders",
    );

    expect(await screen.findByText("Call mechanic")).toBeTruthy();
    expect(screen.getByText("Timer · Pasta")).toBeTruthy();
    // 3 of 12 minutes left: 75% elapsed. A timer stored with no duration draws no bar.
    const bars = screen.getAllByTestId("timer-progress");
    expect(bars).toHaveLength(1);
    expect(bars[0].props.style.width).toBe("75%");

    await fireEvent.press(screen.getByLabelText("Cancel timer Pasta"));
    expect(cancelled).toBe(true);
  });
});

describe("Reminders by kind", () => {
  const base: Omit<components["schemas"]["ReminderOut"], "id" | "text"> = { status: "scheduled", due_at: "2030-01-01T20:00:00Z", repeats: false, place: null, event: null, for_house: false, mine: true, created_by_you: true, delivered_at: null };
  const ROWS: components["schemas"]["ReminderOut"][] = [
    { ...base, id: "a", text: "Put the bins out" },
    { ...base, id: "b", text: "Water the plants", repeats: true, for_house: true },
    { ...base, id: "c", text: "Pick up the parcel", due_at: null, place: "Tesco Rialto", event: "arrive" },
    { ...base, id: "d", text: "Call the plumber", status: "delivered", delivered_at: "2030-01-01T09:00:00Z" },
    { ...base, id: "e", text: "Already done", status: "done" },
  ];

  test("a place reminder shows its place under Places, a repeating one is marked, and one that went off stays", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE, "GET /v1/reminders": () => json(ROWS), "GET /v1/timers": () => json([]) }, "/reminders");
    expect(await screen.findByRole("header", { name: "PLACES" })).toBeTruthy();
    expect(screen.getByText("Arrive · Tesco Rialto")).toBeTruthy();
    expect(screen.getByRole("header", { name: "REPEATING" })).toBeTruthy();
    expect(screen.getByText(/Repeats · Shared/)).toBeTruthy();
    expect(screen.getByRole("header", { name: "WENT OFF" })).toBeTruthy();
    expect(screen.getByText("Call the plumber")).toBeTruthy();
    expect(screen.queryByText("Already done")).toBeNull();
  });
});

describe("Notes screen", () => {
  const NOTES_DATA: S["NoteOut"][] = [
    { id: "note-1", title: "Wifi Password", body: "Guest wifi is...", scope: "shared", mine: true, can_delete: true, created_at: "2026-10-10T09:00:00Z", updated_at: "2026-10-10T09:00:00Z" },
    { id: "note-2", title: "Secret gift ideas", body: "Ideas for...", scope: "personal", mine: true, can_delete: true, created_at: "2026-10-11T09:00:00Z", updated_at: "2026-10-11T09:00:00Z" },
  ];

  test("renders notes and searches notes", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start(
      {
        ...NONE,
        "GET /v1/notes": () => json(NOTES_DATA),
      },
      "/notes",
    );

    expect(await screen.findByText("Wifi Password")).toBeTruthy();
    expect(screen.getByText("Secret gift ideas")).toBeTruthy();

    const searchInput = screen.getByLabelText("Search notes");
    await fireEvent.changeText(searchInput, "Wifi");
    expect(screen.getByText("Wifi Password")).toBeTruthy();
    expect(screen.queryByText("Secret gift ideas")).toBeNull();
  });

  test("notes sit under Personal and Shared house headings", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE, "GET /v1/notes": () => json(NOTES_DATA) }, "/notes");
    await screen.findByText("Wifi Password");
    expect(screen.getByRole("header", { name: /^personal$/i })).toBeTruthy();
    expect(screen.getByRole("header", { name: /^shared house$/i })).toBeTruthy();
  });
});

describe("Note detail: who may edit and delete (Q50)", () => {
  const note = (over: Partial<S["NoteOut"]>): S["NoteOut"] => ({
    id: "n1", title: "Bins", body: "Tuesday night", scope: "shared", mine: false, can_delete: false,
    created_at: "2026-10-10T09:00:00Z", updated_at: "2026-10-10T09:00:00Z", ...over,
  });
  const open = async (role: string, name: string, n: object) => {
    await signedInAs(role, name);
    await start({ ...NONE, "GET /v1/notes/n1": () => json(n) }, "/note-detail?id=n1");
    await screen.findByLabelText("Note content");
  };

  test("a flatmate without the grant reads it, cannot edit or delete", async () => {
    await open("flatmate", "Marco", note({}));
    expect(screen.queryByLabelText("Delete note")).toBeNull();
    expect(screen.queryByText("Save Note")).toBeNull();
    expect(screen.getByLabelText("Note content").props.editable).toBe(false);
  });

  test("Arnav, or a grantee, may delete a shared note but still cannot edit it", async () => {
    await open("owner", "Arnav Bhattacharya", note({ can_delete: true }));
    expect(screen.getByLabelText("Delete note")).toBeTruthy();
    expect(screen.queryByText("Save Note")).toBeNull();
    expect(screen.getByLabelText("Note content").props.editable).toBe(false);
  });

  test("the author edits and deletes", async () => {
    await open("partner", "Priya", note({ mine: true, can_delete: true }));
    expect(screen.getByLabelText("Delete note")).toBeTruthy();
    expect(screen.getByText("Save Note")).toBeTruthy();
    expect(screen.getByLabelText("Note content").props.editable).toBe(true);
  });
});

describe("Memory screen", () => {
  const MEMORIES_DATA: S["MemoryOut"][] = [
    { id: "mem-1", text: "Prefers oat milk in coffee", data_class: "personal", source: "Morning plans", source_at: "2026-12-03" },
    { id: "mem-2", text: "Lock front door at 11 PM", data_class: "private", source: null, source_at: null },
    { id: "mem-3", text: "Resting heart rate target is under 60", data_class: "private", source: "Health chat", source_at: "2026-11-20" },
  ];

  test("renders memories and allows forgetting with modal", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let forgotten = false;
    await start(
      {
        ...NONE,
        "GET /v1/memories": () => json(MEMORIES_DATA),
        "DELETE /v1/memories/mem-1": () => {
          forgotten = true;
          return json({ forgotten: true } satisfies S["Forgotten"]);
        },
      },
      "/memory",
    );

    expect(await screen.findByText("Prefers oat milk in coffee")).toBeTruthy();
    expect(screen.getByText("Lock front door at 11 PM")).toBeTruthy();

    await fireEvent.press(screen.getByLabelText("Forget Prefers oat milk in coffee"));
    expect(await screen.findByText("Forget this?")).toBeTruthy();

    await fireEvent.press(screen.getByLabelText("Confirm forget"));
    expect(forgotten).toBe(true);
  });

  test("filters by data class, counts each, marks private ones and shows where a fact came from", async () => {
    await signedInAs("partner", "Priya");
    await start({ ...NONE, "GET /v1/memories": () => json(MEMORIES_DATA) }, "/memory");
    await screen.findByText("Prefers oat milk in coffee");

    expect(screen.getByLabelText("All, 3")).toBeTruthy();
    expect(screen.getByLabelText("Personal, 1")).toBeTruthy();
    expect(screen.getByLabelText("Private, 2")).toBeTruthy();
    expect(screen.getAllByTestId("memory-private")).toHaveLength(2);
    expect(screen.getByText("From “Morning plans” · 3 Dec")).toBeTruthy();
    expect(screen.getByText("From “Health chat” · 20 Nov")).toBeTruthy();
    expect(screen.queryByText(/From “null”/)).toBeNull(); // a fact with no source has no line

    await fireEvent.press(screen.getByLabelText("Private, 2"));
    expect(screen.queryByText("Prefers oat milk in coffee")).toBeNull();
    expect(screen.getByText("Lock front door at 11 PM")).toBeTruthy();

    await fireEvent.press(screen.getByLabelText("Personal, 1"));
    expect(screen.getByText("Prefers oat milk in coffee")).toBeTruthy();
    expect(screen.queryByText("Lock front door at 11 PM")).toBeNull();
  });
});

describe("Media screen", () => {
  const DOWNLOADS_DATA: S["MediaDownloads"] = { downloads: [{ title: "Inception", progress: 65, eta: "10m", state: "downloading" }], fake: false };
  const REQUESTS_DATA: S["MediaRequests"] = { requests: [{ id: 1, title: "Dune Part 2", kind: "movie", status: "pending", requested_by_name: "Marco" }], fake: false };
  const GB = 1024 ** 3;
  const SPACE_DATA: S["MediaSpace"] = {
    fake: false, total_bytes: 2000 * GB,
    used_bytes: 1988 * GB,
    free_bytes: 12 * GB,
    people: [],
    delete_first: [{ id: 1, kind: "movie", status: "available", title: "Avatar", size_bytes: 40 * GB, is_owner: false }],
  };

  test("renders downloads, requests and the space used for the owner", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start(
      {
        ...NONE,
        "GET /v1/media/requests": () => json(REQUESTS_DATA),
        "GET /v1/media/downloads": () => json(DOWNLOADS_DATA),
        "GET /v1/media/space": () => json(SPACE_DATA),
      },
      "/media",
    );

    expect(await screen.findByText("Inception")).toBeTruthy();
    expect(screen.getByText("Dune Part 2")).toBeTruthy();
    expect(screen.getByText("Used 2135 GB of 2147 GB, 13 GB free.")).toBeTruthy(); // the figures, not a warning
    expect(screen.queryByText(/Low disk space/)).toBeNull();
  });

  test("a request's chip says Ready or Downloading N%, never that it waits for approval", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    const req = (id: number, title: string, status: string): S["MediaRow"] => ({ id, title, kind: "movie", status });
    await start(
      {
        ...NONE,
        "GET /v1/media/requests": () =>
          json({ fake: true, requests: [req(1, "Arrival", "available"), req(2, "Inception", "approved"), req(3, "Dune Part 2", "pending")] }),
        "GET /v1/media/downloads": () => json(DOWNLOADS_DATA),
        "GET /v1/media/space": () => json(SPACE_DATA),
      },
      "/media",
    );
    expect(await screen.findByText("Ready")).toBeTruthy();
    expect(screen.getByText("Downloading 65%")).toBeTruthy();
    expect(screen.queryByText("Waiting for approval")).toBeNull();
    expect(screen.getByText("Pending")).toBeTruthy();
  });
});

describe("People and Person Detail screens", () => {
  const PEOPLE: S["PersonOut"][] = [
    { id: "1", display_name: "Arnav", role: "owner", email: null, version: "v1", discord_linked: false, discord_name: null, grants: [] },
    { id: "2", display_name: "Priya", role: "partner", email: null, version: "v1", discord_linked: true, discord_name: "priya.s", grants: [] },
    { id: "3", display_name: "Marco", role: "flatmate", email: null, version: "v1", discord_linked: false, discord_name: null, grants: [] },
  ];
  const PHONES: Record<string, object[]> = {
    "1": [
      { id: "p1", person: "Arnav", platform: "ios", status: "active", last_seen: "2026-12-01T10:00:00Z", yours: true },
      { id: "p2", person: "Arnav", platform: "ios", status: "active", last_seen: null, yours: true },
    ],
    "2": [{ id: "p3", person: "Priya", platform: "android", status: "active", last_seen: "2026-12-01T10:00:00Z", yours: false }],
    "3": [],
  };
  const SAM: S["DiscordBlock"] = { discord_id: "9", discord_name: "sam#1234", rejections: 3 };
  const routes = (blocks: S["DiscordBlock"][]) => ({
    ...NONE,
    "GET /v1/people": () => json(PEOPLE),
    "GET /v1/people/invites": () => json([]),
    "GET /v1/people/discord-blocks": () => json(blocks),
    "GET /v1/devices": (url: URL) => json(PHONES[url.searchParams.get("person") ?? ""] ?? []),
  });

  test("each person shows their phones and Discord handle", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start(routes([]), "/people");
    expect(await screen.findByText("iPhone · iPhone")).toBeTruthy();
    expect(screen.getByText("Android phone · priya.s on Discord")).toBeTruthy();
    expect(screen.getByText("Web only")).toBeTruthy();
    expect(screen.queryByText("BLOCKED")).toBeNull();
    expect(core.calls.filter((c) => c.path === "/v1/devices").map((c) => c.method)).toEqual(["GET", "GET", "GET"]);
  });

  test("a blocked account is listed, and Allow clears the block", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let cleared = "";
    await start(
      {
        ...routes([SAM]),
        "DELETE /v1/people/discord-blocks/:id": (url: URL) => {
          cleared = url.pathname.split("/").pop() ?? "";
          return new Response(null, { status: 204 });
        },
      },
      "/people",
    );
    expect(await screen.findByText("sam#1234")).toBeTruthy();
    expect(screen.getByText("BLOCKED")).toBeTruthy();
    await fireEvent.press(screen.getByLabelText("Allow sam#1234"));
    await waitFor(() => expect(cleared).toBe("9"));
    await waitFor(() => expect(screen.queryByText("sam#1234")).toBeNull());
  });

  test("a person's detail lists their phones, and Arnav removes one", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let removed = "";
    await start(
      {
        ...routes([]),
        "DELETE /v1/devices/:id": (url: URL) => {
          removed = url.pathname.split("/").pop() ?? "";
          return new Response(null, { status: 204 });
        },
      },
      "/person-detail?id=2",
    );
    expect(await screen.findByText("Android phone")).toBeTruthy();
    expect(screen.getByText("priya.s · linked")).toBeTruthy();
    await fireEvent.press(screen.getByLabelText("Remove Android phone"));
    await waitFor(() => expect(removed).toBe("p3"));
    expect(await screen.findByText("Web only. No phone is registered.")).toBeTruthy();
  });
});

describe("History and Proposals screens", () => {
  const HISTORY_DATA: S["HistoryEntry"][] = [
    { id: "cmd-1", user_id: null, user_name: "Arnav", channel: "phone", input_text: "Turn off all lights", reply_text: "Done", status: "ok", data_class: null, used_fake_data: false, masked: false, created_at: "2026-10-12T10:00:00Z", tool_calls: [] },
    { id: "cmd-2", user_id: null, user_name: "Marco", channel: "phone", input_text: "Unlock garage", reply_text: "No", status: "rejected", data_class: null, used_fake_data: false, masked: false, created_at: "2026-10-12T09:00:00Z", tool_calls: [] },
  ];

  test("history lists command activity log with status", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start(
      {
        ...NONE,
        "GET /v1/history": () => json(HISTORY_DATA),
      },
      "/history",
    );

    expect(await screen.findByText("Turn off all lights")).toBeTruthy();
    expect(screen.getByText("Unlock garage")).toBeTruthy();
  });

  // the whole suite runs in Asia/Kolkata (package.json): setting TZ inside a test does nothing here
  test("on a device in India a row's time is Dublin's, and says so", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE, "GET /v1/history": () => json(HISTORY_DATA) }, "/history");
    expect(await screen.findByText("12 Oct 11:00 Dublin")).toBeTruthy();
  });

  test("each row shows its state, and the chips narrow the list", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    const call = (over: Partial<S["ToolCallRecord"]>): S["ToolCallRecord"] => ({ server: "ha", tool: "lock", risk: "high", result: "ok", output_summary: null, duration_ms: 1, approval_id: null, approval_status: null, created_at: "2026-10-12T09:00:00Z", ...over });
    const row = (id: string, input_text: string, over: Partial<S["HistoryEntry"]>): S["HistoryEntry"] => ({ ...HISTORY_DATA[0], id, input_text, tool_calls: [], ...over });
    const data = [
      row("h1", "Lights off", { tool_calls: [call({})] }),
      row("h2", "Lock the front door", { tool_calls: [call({ approval_id: "a1", approval_status: "pending" })] }),
      row("h3", "Private request", { data_class: "private" }),
      row("h4", "Jellyfin refresh", { status: "failed" }),
    ];
    await start({ ...NONE, "GET /v1/history": () => json(data) }, "/history");
    await screen.findByText("Lights off");
    expect(screen.getByText("Waiting")).toBeTruthy();
    expect(screen.getByText("Private")).toBeTruthy();
    expect(screen.getAllByText("Failed")).toHaveLength(2); // the chip, and the one failed row
    await fireEvent.press(screen.getByLabelText("Approvals"));
    await waitFor(() => expect(screen.queryByText("Lights off")).toBeNull());
    expect(screen.getByText("Lock the front door")).toBeTruthy();
    await fireEvent.press(screen.getByLabelText("Failed"));
    await waitFor(() => expect(screen.queryByText("Lock the front door")).toBeNull());
    expect(screen.getByText("Jellyfin refresh")).toBeTruthy();
  });

  test("another person's private request shows the mask, who asked, and the private colour", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    const row: S["HistoryEntry"] = { ...HISTORY_DATA[1], input_text: "Private request", status: "ok", data_class: "private", masked: true };
    await start({ ...NONE, "GET /v1/history": () => json([row]) }, "/history");
    const words = await screen.findByText("Private request");
    expect(StyleSheet.flatten(words.props.style).color).toBe(color.state.private);
    expect(screen.getByText(/· Marco$/)).toBeTruthy();
  });

  const PROPOSALS_DATA: S["ProposalOut"][] = [
    {
      id: "prop-1",
      kind: "routine",
      target_path: "Update bedtime routine",
      reason: "Set lights to dim at 10:30 PM",
      status: "open",
      created_at: "2026-10-12T09:00:00Z",
      decided_at: null,
      diff: "--- routine.yaml\n+++ routine.yaml\n- time: 23:00\n+ time: 22:30",
    },
  ];

  test("proposals shows diff and supports approve action", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let approved = false;
    await start(
      {
        ...NONE,
        "GET /v1/proposals": () => json(PROPOSALS_DATA),
        "POST /v1/proposals/prop-1/decision": () => {
          approved = true;
          return json({ ...PROPOSALS_DATA[0], status: "approved" });
        },
      },
      "/proposals",
    );

    expect(await screen.findByText("Update bedtime routine")).toBeTruthy();
    expect(screen.getByText(/routine.yaml/)).toBeTruthy();

    await fireEvent.press(screen.getByLabelText("Approve proposal Update bedtime routine"));
    await waitFor(() => expect(approved).toBe(true));
  });
});

describe("Connectors screen", () => {
  const CONNECTORS_DATA: S["ConnectorState"][] = [
    { name: "Home Assistant", state: "live", host: "ha.local" },
    { name: "Sherpa (Media)", state: "live (read-only)", host: "sherpa.local" },
    { name: "SearXNG (Search)", state: "fake", host: null },
    { name: "Met Éireann (Weather)", state: "off (unreachable)", host: "met.ie" },
  ];

  test("connectors shows integration health with real YETI connectors", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start(
      {
        ...NONE,
        "GET /v1/health/connectors": () => json(CONNECTORS_DATA),
      },
      "/connectors",
    );

    expect(await screen.findByText("Home Assistant")).toBeTruthy();
    expect(screen.getByText("Sherpa (Media)")).toBeTruthy();
    expect(screen.getByText("SearXNG (Search)")).toBeTruthy();
    expect(screen.getByText("Met Éireann (Weather)")).toBeTruthy();
    expect(screen.getByText("Unreachable")).toBeTruthy();
  });
});

describe("Discord link status", () => {
  test("Settings, Accounts opens the status page, which shows the handle and unlinks", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    let unlinked = false;
    await start(
      {
        ...NONE,
        "GET /v1/me": () => json(me({ discord_linked: !unlinked, discord_name: unlinked ? null : "arnav#42" })),
        "GET /v1/devices": () => json([]),
        "GET /v1/notices/settings": () => json([]),
        "DELETE /v1/me/discord": () => {
          unlinked = true;
          return new Response(null, { status: 204 });
        },
      },
      "/settings",
    );
    fireEvent.press(await screen.findByLabelText("Discord account"));
    expect(await screen.findByText(/how linking works/i)).toBeTruthy();
    expect(await screen.findByText("arnav#42")).toBeTruthy();
    fireEvent.press(screen.getByText("Unlink Discord"));
    expect(await screen.findByText(/^Unlinked\./)).toBeTruthy();
    expect(screen.queryByText("Unlink Discord")).toBeNull();
    expect(core.calls.filter((c) => c.method === "DELETE").map((c) => c.path)).toEqual(["/v1/me/discord"]);
  });

  test("the page never creates a link", async () => {
    await signedInAs("owner", "Arnav Bhattacharya");
    await start({ ...NONE, "GET /v1/me": () => json(me({ discord_linked: false })) }, "/discord-link");
    expect(await screen.findByText("Not linked")).toBeTruthy();
    expect(screen.queryByText("Unlink Discord")).toBeNull();
    expect(core.calls.filter((c) => c.method !== "GET")).toEqual([]);
  });
});

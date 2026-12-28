import type { Body } from "./day";
import { afterAll, beforeAll, describe, expect, test } from "vitest";

import { clockTime, dublinDay, dublinHour, dublinToday, linkParts, legLine, lowSpace, reminderWhen, timetableAge, timetableState, weatherLines } from "./day";

describe("dublinDay", () => {
  test("00:30 Irish summer time is already the new day, though UTC is not", () => {
    const now = new Date("2026-06-14T23:30:00Z");
    expect(dublinDay(0, now)).toBe("2026-06-15");
    expect(dublinDay(1, now)).toBe("2026-06-16");
  });
  test("tomorrow is one calendar day on, across the night the clocks go back", () => {
    expect(dublinDay(1, new Date("2026-10-24T23:30:00Z"))).toBe("2026-10-26");
  });
});

test("a leg and the weather read as one line each", () => {
  expect(legLine({ mode: "bus", route: "39A", board: "08:50", alight: "09:02", live: true })).toBe("Bus 39A · 08:50 → 09:02");
  expect(legLine({ mode: "luas", route: "Red", board: "08:30", alight: "08:44", live: false })).toBe("Luas Red · 08:30 → 08:44 (timetable)");
  expect(weatherLines({ at: "07:00", temp: 9, summary: "Light rain", low: 7, high: 14, rain_mm: 2.4, warning: "Yellow Wind warning", fake: true })).toEqual({
    now: "9° · Light rain at 07:00",
    day: "High 14° · Low 7° · rain expected · Yellow Wind warning (demo data)",
  });
});

test("only http and https addresses become links, without the full stop after them", () => {
  expect(linkParts("See https://a.example/x?q=1&r=2. Or (http://b.example).")).toEqual([
    { text: "See " },
    { text: "https://a.example/x?q=1&r=2", url: "https://a.example/x?q=1&r=2" },
    { text: ". Or (" },
    { text: "http://b.example", url: "http://b.example" },
    { text: ")." },
  ]);
  expect(linkParts("javascript:alert(1)")).toEqual([{ text: "javascript:alert(1)" }]);
  const urls = (text: string) => linkParts(text).flatMap((p) => p.url ?? []);
  expect(urls("(see https://w.example/wiki/Dune_(novel)).")).toEqual(["https://w.example/wiki/Dune_(novel)"]);
  expect(urls("[https://a.example/x](https://a.example/y)")).toEqual(["https://a.example/x", "https://a.example/y"]);
});

test("the greeting, the date and a reminder's time are Dublin's, not the device's", () => {
  const was = process.env.TZ;
  process.env.TZ = "Europe/Dublin"; // no label here; the label has its own tests below
  const now = new Date("2026-12-24T22:30:00Z");
  expect(dublinHour(now)).toBe(22);
  expect(dublinToday(now)).toMatch(/Thursday.? 24 December/);
  const r = { id: "r", text: "x", status: "scheduled", due_at: "2026-06-30T23:30:00Z", repeats: true, place: null, event: null, delivered_at: null, mine: true, created_by_you: true, for_house: false };
  expect(reminderWhen(r)).toBe("Wed 00:30");
  // a one-off on another day says which day; today's is the time alone
  expect(reminderWhen({ ...r, repeats: false, due_at: "2026-12-25T18:00:00Z" }, now)).toMatch(/^Fri.? 25 Dec 18:00$/);
  expect(reminderWhen({ ...r, repeats: false, due_at: "2026-12-24T23:00:00Z" }, now)).toBe("23:00");
  if (was === undefined) delete process.env.TZ;
    else process.env.TZ = was;
});

// checked by tsc: a fixture cannot borrow another model's field
// @ts-expect-error id is not a field of Ticked, and no model is just {id, done}
export const borrowed: Body = { id: "x", done: true };

describe("times on the house's clock, seen from a device in India", () => {
  const was = process.env.TZ;
  beforeAll(() => { process.env.TZ = "Asia/Kolkata"; });
  afterAll(() => { if (was === undefined) delete process.env.TZ;
    else process.env.TZ = was; });
  // 21:30 UTC on 14 June: 22:30 in Dublin, 03:00 on the 15th in Kolkata
  const at = "2026-06-14T21:30:00Z";

  test("Dublin's time, labelled", () => {
    expect(clockTime(at, new Date("2026-06-14T22:00:00Z"))).toBe("22:30 Dublin");
  });
  test("the day is Dublin's day, not the device's", () => {
    expect(clockTime(at, new Date("2026-06-15T12:00:00Z"))).toBe("Sun 22:30 Dublin");
    expect(clockTime(at, new Date("2026-06-15T12:00:00Z"), { day: "numeric", month: "short" })).toBe("14 Jun 22:30 Dublin");
  });
  test("no label when the device is in Dublin", () => {
    process.env.TZ = "Europe/Dublin";
    expect(clockTime(at, new Date("2026-06-14T22:00:00Z"))).toBe("22:30");
    process.env.TZ = "Asia/Kolkata";
  });
  test("a reminder carries the label too, a place does not", () => {
    const base = { id: "1", text: "x", status: "active", repeats: null, place: null, event: null, due_at: at } as unknown as Parameters<typeof reminderWhen>[0];
    expect(reminderWhen(base, new Date("2026-06-14T22:00:00Z"))).toBe("22:30 Dublin");
    expect(reminderWhen({ ...base, place: "home", event: "arrive" })).toBe("Arrive · home");
  });
});

test("space is low only below a tenth free", () => {
  expect(lowSpace({ free_bytes: 99, total_bytes: 1000 })).toBe(true);
  expect(lowSpace({ free_bytes: 100, total_bytes: 1000 })).toBe(false);
});

test("the timetable says what the last check came to, and how old the file is", () => {
  const t = { mode: "live", checking: false, result: "current", dated: "2026-12-21", version: null, checked_at: null } as const;
  expect(timetableState(t)).toBe("Up to date");
  expect(timetableState({ ...t, checking: true })).toBe("Checking…");
  expect(timetableState({ ...t, result: "updated" })).toBe("Updated");
  expect(timetableState({ ...t, result: "failed" })).toBe("Couldn’t download: try again later");
  expect(timetableState({ ...t, result: null })).toBe("Not checked yet");
  expect(timetableState({ ...t, mode: "demo" })).toBe("(demo data)");
  expect(timetableState({ ...t, mode: "off" })).toBe("Not set up");
  expect(timetableState(null)).toBe("Couldn’t be read");
  expect(timetableAge(t)).toBe("Published 21 Dec");
  expect(timetableAge({ ...t, dated: null, version: "v7" })).toBe("Version v7");
  expect(timetableAge({ ...t, dated: null })).toBe("Date not known yet");
});

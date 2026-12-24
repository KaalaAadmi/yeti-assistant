import { describe, expect, test } from "vitest";

import { dublinDay, linkParts, legLine, weatherLines } from "./day";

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
});

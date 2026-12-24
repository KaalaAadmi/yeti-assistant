// What both apps work out the same way from core's answers.
import type { components } from "./schema";

/** A Dublin calendar date, `add` days from today: never the UTC one, which is a day behind after midnight in summer. */
export function dublinDay(add = 0, now = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Dublin", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
  const of = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  return new Date(Date.UTC(of("year"), of("month") - 1, of("day") + add)).toISOString().slice(0, 10);
}

export function legLine(leg: components["schemas"]["Leg"]): string {
  return `${leg.mode === "bus" ? "Bus" : "Luas"} ${leg.route} · ${leg.board} → ${leg.alight}${leg.live ? "" : " (timetable)"}`;
}

/** When a reminder goes off: a place, a time, or for a repeating one the next day and time. */
export function reminderWhen(r: components["schemas"]["ReminderOut"]): string {
  if (r.place) return `${(r.event ?? "").replace(/^./, (c) => c.toUpperCase())} · ${r.place}`;
  if (!r.due_at) return "";
  const due = new Date(r.due_at);
  const time = due.toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" });
  return r.repeats ? `${due.toLocaleDateString("en-IE", { weekday: "short" })} ${time}` : time;
}

export function weatherLines(w: components["schemas"]["WeatherCard"]) {
  const day = [`High ${w.high}°`, `Low ${w.low}°`, w.rain_mm >= 1 ? "rain expected" : "mostly dry", w.warning].filter(Boolean).join(" · ");
  return { now: `${w.temp}° · ${w.summary} at ${w.at}`, day: w.fake ? `${day} (demo data)` : day };
}

export type LinkPart = { text: string; url?: string };

/** A reply cut into plain text and web addresses. Only http and https ever become a link. */
export function linkParts(text: string): LinkPart[] {
  const parts: LinkPart[] = [];
  let from = 0;
  for (const found of text.matchAll(/https?:\/\/[^\s<>"'`]+/g)) {
    const url = found[0].replace(/[.,;:!?)\]}*]+$/, "");
    if (found.index > from) parts.push({ text: text.slice(from, found.index) });
    parts.push({ text: url, url });
    from = found.index + url.length;
  }
  if (from < text.length) parts.push({ text: text.slice(from) });
  return parts;
}

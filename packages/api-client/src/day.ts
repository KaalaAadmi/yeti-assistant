// What both apps work out the same way from core's answers.
import type { components } from "./schema";

/** A Dublin calendar date, `add` days from today: never the UTC one, which is a day behind after midnight in summer. */
export function dublinDay(add = 0, now = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Dublin", year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
  const of = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  return new Date(Date.UTC(of("year"), of("month") - 1, of("day") + add)).toISOString().slice(0, 10);
}

const HOUSE = { timeZone: "Europe/Dublin" } as const;

/** The hour on the house's clock, for "Good morning". */
export function dublinHour(now = new Date()): number {
  return Number(now.toLocaleTimeString("en-IE", { ...HOUSE, hour: "2-digit", hourCycle: "h23" }).slice(0, 2));
}

/** A moment on the house's clock: "22:30", with the day when it isn't today in Dublin, and
 *  "Dublin" when this device's own clock would say otherwise. */
export function clockTime(at: string | Date, now: Date = new Date(), day: Intl.DateTimeFormatOptions = { weekday: "short" }): string {
  const d = new Date(at);
  const time = d.toLocaleTimeString("en-IE", { ...HOUSE, hour: "2-digit", minute: "2-digit" });
  const dated = dublinDay(0, d) === dublinDay(0, now) ? time : `${d.toLocaleDateString("en-IE", { ...HOUSE, ...day })} ${time}`;
  return dated + elsewhere(d);
}

const elsewhere = (d: Date) => (d.toLocaleString("en-GB", HOUSE) === d.toLocaleString("en-GB") ? "" : " Dublin");

/** Under a tenth of the disk free: both apps warn (Q90). */
export function lowSpace(space: { free_bytes: number; total_bytes: number }): boolean {
  return space.free_bytes < space.total_bytes / 10;
}

export function dublinToday(now = new Date()): string {
  return now.toLocaleDateString("en-IE", { ...HOUSE, weekday: "long", day: "numeric", month: "long" });
}

/** The System screen's line for what the backup job last reported, the same in both apps. */
export function backupLine(b: components["schemas"]["LastBackup"] | null): string {
  if (!b) return "No report yet";
  return `${b.ok ? "OK" : `Failed at: ${b.step}`}, ${clockTime(b.at, new Date(), { day: "numeric", month: "short" })}`;
}

type Timetable = components["schemas"]["TimetableStatus"] | null;

/** What the last check of the bus and Luas timetable came to, in both apps' words. */
export function timetableState(t: Timetable): string {
  if (!t) return "Couldn’t be read";
  if (t.mode !== "live") return t.mode === "demo" ? "(demo data)" : "Not set up";
  if (t.checking) return "Checking…";
  if (!t.result) return "Not checked yet";
  return { current: "Up to date", updated: "Updated", failed: "Couldn’t download: try again later" }[t.result];
}

/** Which timetable is in use and when it was last asked about, so a stale one shows. */
export function timetableAge(t: Timetable): string {
  if (!t) return "";
  const published = t.dated && `Published ${new Date(`${t.dated}T12:00:00Z`).toLocaleDateString("en-IE", { ...HOUSE, day: "numeric", month: "short" })}`;
  const checked = t.checked_at && `checked ${clockTime(t.checked_at, new Date(), { day: "numeric", month: "short" })}`;
  return [published, t.version && `${published ? "version" : "Version"} ${t.version}`, checked].filter(Boolean).join(" · ") || "Date not known yet";
}

/** Where a request came from, as History names it. */
export const CHANNEL: Record<string, string> = { voice: "Voice", ios: "Phone", android: "Phone", web: "Web", desktop: "Desktop", discord: "Discord", openwebui: "Open WebUI", routine: "Schedule" };

export const MEDIA_KINDS = ["movie", "series", "anime", "music", "book", "comic", "manga"] as const satisfies readonly components["schemas"]["MediaRequest"]["kind"][];
export const MEDIA_KIND_LABEL: Record<string, string> = { movie: "Film", series: "Series", anime: "Anime", music: "Music", book: "Book", comic: "Comic", manga: "Manga" };

export function legLine(leg: components["schemas"]["Leg"]): string {
  return `${leg.mode === "bus" ? "Bus" : "Luas"} ${leg.route} · ${leg.board} → ${leg.alight}${leg.live ? "" : " (timetable)"}`;
}

/** When a reminder goes off: a place, a time, or for a repeating one the next day and time. */
export function reminderWhen(r: components["schemas"]["ReminderOut"], now = new Date()): string {
  if (r.place) return `${(r.event ?? "").replace(/^./, (c) => c.toUpperCase())} · ${r.place}`;
  if (!r.due_at) return "";
  const due = new Date(r.due_at);
  const time = due.toLocaleTimeString("en-IE", { ...HOUSE, hour: "2-digit", minute: "2-digit" });
  if (!r.repeats && dublinDay(0, due) === dublinDay(0, now)) return time + elsewhere(due);
  const day = due.toLocaleDateString("en-IE", { ...HOUSE, weekday: "short", ...(r.repeats ? {} : { day: "numeric", month: "short" }) });
  return `${day.replace(",", "")} ${time}${elsewhere(due)}`;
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
  for (const found of text.matchAll(/https?:\/\/[^\s<>"'`\]]+/g)) {
    let url = found[0].replace(/[.,;:!?}*]+$/, "");
    // a ")" that closes a bracket inside the address is part of it
    while (url.endsWith(")") && url.split(")").length > url.split("(").length) url = url.slice(0, -1).replace(/[.,;:!?}*]+$/, "");
    if (found.index > from) parts.push({ text: text.slice(from, found.index) });
    parts.push({ text: url, url });
    from = found.index + url.length;
  }
  if (from < text.length) parts.push({ text: text.slice(from) });
  return parts;
}

type Schemas = components["schemas"];
/** What a test's fake core may answer with: core's own shapes, so a made-up field fails `tsc`. */
// A plain union lets a fixture borrow a field from any other model; this forbids the foreign ones.
// keys a model names; an open `{[key: string]: unknown}` one names none
type Named<T> = T extends unknown ? keyof { [K in keyof T as string extends K ? never : number extends K ? never : K]: 0 } : never;
type Exact<T, All extends PropertyKey = Named<T>> = T extends unknown ? T & Partial<Record<Exclude<All, keyof T>, never>> : never;
type Model = Exact<Schemas[keyof Schemas] | { detail: string }>;
export type Body = Model | Model[] | string[] | null; // null: a 204

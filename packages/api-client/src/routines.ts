// What both apps' routine editors share.
import type { components } from "./schema";

export type RoutineDef = components["schemas"]["RoutineDef"];
export type RoutineStep = components["schemas"]["Step"];
export type RoutineTrigger = components["schemas"]["Trigger"];
export type HomeRoutines = components["schemas"]["HomeRoutinesOut"];
/** `unsaved`: asked for but not signed yet, so there is nothing to run or delete. */
export type Draft = { id?: string; unsaved?: boolean; definition: RoutineDef };

/** "22:30", with the day when it isn't today (a waiting routine lasts until tomorrow). */
export function clockTime(at: string | Date, now: Date = new Date()): string {
  const d = new Date(at);
  const time = d.toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === now.toDateString() ? time : `${d.toLocaleDateString("en-IE", { weekday: "short" })} ${time}`;
}

export const TRIGGERS = [
  ["time", "At a time"],
  ["sun", "Sunrise or sunset"],
  ["zone", "Arrive or leave"],
  ["wake", "When I'm up"],
  ["leave_by", "Before leave-by"],
  ["calendar", "Calendar event"],
] as const;

export const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const DAY_MODES = ["Every day", "Weekdays", "Weekends", "Pick days"] as const;
export type DayMode = (typeof DAY_MODES)[number];
const SETS = { Weekdays: [0, 1, 2, 3, 4], Weekends: [5, 6] };

export const dayMode = (d: RoutineDef["days"]): DayMode =>
  d === "every" ? "Every day" : d.join() === SETS.Weekdays.join() ? "Weekdays" : d.join() === SETS.Weekends.join() ? "Weekends" : "Pick days";

export const daysFor = (mode: DayMode): RoutineDef["days"] => (mode === "Every day" ? "every" : mode === "Pick days" ? [0] : SETS[mode]);

export const newDraft = (steps: RoutineStep[] = []): Draft => ({
  definition: { name: "", trigger: { type: "time", at: "22:30" } as RoutineTrigger, days: "every", steps, only_if_home: false },
});

/** The trigger as it starts when its kind is picked. */
export const triggerOf = (type: string): RoutineTrigger =>
  ({ type, at: "22:30", event: type === "sun" ? "sunset" : "arrive", zone: "Home", minutes_before: 10, offset_minutes: 0 }) as RoutineTrigger;

const KEEP: Record<string, string[]> = {
  time: ["at"],
  sun: ["event", "offset_minutes"],
  zone: ["event", "zone"],
  wake: [],
  leave_by: ["minutes_before"],
  calendar: ["minutes_before", "title"],
};

const pick = (o: object, keys?: string[]) =>
  Object.fromEntries(Object.entries(o).filter(([k, v]) => v !== null && v !== undefined && v !== "" && (!keys || keys.includes(k))));

/** Only what this kind of trigger and these steps use: core refuses anything else. */
export const cleanRoutine = (d: RoutineDef): RoutineDef => ({
  ...d,
  trigger: pick(d.trigger, ["type", ...KEEP[d.trigger.type]]) as RoutineTrigger,
  steps: d.steps.map((s) => pick(s) as RoutineStep),
});

/** A decision can come back 200 and have done nothing: the approval was replaced or had expired. */
export const SETTLED = "This was replaced or has expired.";
export const tookEffect = (approval: { status: string }, decision: "approve" | "reject") => approval.status === (decision === "approve" ? "approved" : "rejected");

"use client";

import { Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { signWithPasskey } from "@/passkey";
import type { components } from "@yeti/api-client";
import { light } from "@yeti/design-tokens";
import type { Me } from "@/session";

type Def = components["schemas"]["RoutineDef"];
type Step = components["schemas"]["Step"];
type Trigger = components["schemas"]["Trigger"];
type Listing = components["schemas"]["HomeRoutinesOut"];
export type Device = components["schemas"]["DeviceOut"];
export type Draft = { id?: string; definition: Def };

const TRIGGERS = [
  ["time", "At a time"],
  ["sun", "Sunrise or sunset"],
  ["zone", "Arrive or leave"],
  ["wake", "When I'm up"],
  ["leave_by", "Before leave-by"],
  ["calendar", "Calendar event"],
] as const;
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const SETS = { Weekdays: [0, 1, 2, 3, 4], Weekends: [5, 6] };
const daysMode = (d: Def["days"]) =>
  d === "every" ? "Every day" : (Object.entries(SETS).find(([, v]) => v.join() === d.join())?.[0] ?? "Pick days");

export const newDraft = (steps: Step[] = []): Draft => ({
  definition: { name: "", trigger: { type: "time", at: "22:30" } as Trigger, days: "every", steps, only_if_home: false },
});

/** Only what this kind of trigger and these steps use: core refuses anything else. */
function clean(d: Def): Def {
  const t = d.trigger;
  const keep: Record<string, string[]> = {
    time: ["at"],
    sun: ["event", "offset_minutes"],
    zone: ["event", "zone"],
    wake: [],
    leave_by: ["minutes_before"],
    calendar: ["minutes_before", "title"],
  };
  const pick = (o: object, keys?: string[]) =>
    Object.fromEntries(Object.entries(o).filter(([k, v]) => v !== null && v !== undefined && v !== "" && (!keys || keys.includes(k))));
  return { ...d, trigger: pick(t, ["type", ...keep[t.type]]) as Trigger, steps: d.steps.map((s) => pick(s) as Step) };
}

const number = (text: string) => (text === "" ? null : Number(text));

function StepFields({ n, step, devices, change, remove }: { n: number; step: Step; devices: Device[]; change: (s: Step) => void; remove?: () => void }) {
  const domain = devices.find((d) => d.name === step.device)?.domain;
  const actions = domain === "light" ? ["on", "off", "set"] : domain === "scene" ? ["on"] : ["on", "off"];
  const bare = { brightness: null, color: null, temperature: null, over_minutes: null };
  return (
    <fieldset>
      <legend>Step {n}</legend>
      <label>
        Device
        <select value={step.device} onChange={(e) => change({ ...step, ...bare, device: e.target.value, action: "on" })}>
          {devices.map((d) => (
            <option key={d.name}>{d.name}</option>
          ))}
        </select>
      </label>
      <label>
        Action
        <select value={step.action} onChange={(e) => change({ ...step, ...(e.target.value === "set" ? {} : bare), action: e.target.value as Step["action"] })}>
          {actions.map((a) => (
            <option key={a} value={a}>{a === "on" ? "Turn on" : a === "off" ? "Turn off" : "Set"}</option>
          ))}
        </select>
      </label>
      {step.action === "set" && (
        <>
          <label>
            Brightness %
            <input type="number" min={1} max={100} value={step.brightness ?? ""} onChange={(e) => change({ ...step, brightness: number(e.target.value) })} />
          </label>
          <label>
            Colour
            <select value={step.color ?? ""} onChange={(e) => change({ ...step, color: e.target.value || null, temperature: null })}>
              <option value="">Unchanged</option>
              {light.swatches.map((s) => (
                <option key={s.css} value={s.css}>{s.name}</option>
              ))}
              {step.color && !light.swatches.some((s) => s.css === step.color) && <option value={step.color}>{step.color}</option>}
            </select>
          </label>
          <label>
            White (K)
            <input type="number" min={2500} max={6500} step={100} value={step.temperature ?? ""} onChange={(e) => change({ ...step, temperature: number(e.target.value), color: null })} />
          </label>
          <label>
            Fade over (minutes)
            <input type="number" min={1} max={60} value={step.over_minutes ?? ""} onChange={(e) => change({ ...step, over_minutes: number(e.target.value) })} />
          </label>
        </>
      )}
      <label>
        At a later time
        <input type="time" value={step.at ?? ""} onChange={(e) => change({ ...step, at: e.target.value || null })} />
      </label>
      {remove && (
        <button type="button" onClick={remove} aria-label={`Remove step ${n}`}>
          <Trash2 size={16} aria-hidden="true" />
        </button>
      )}
    </fieldset>
  );
}

/** The routines list and the editor. Saving asks core; a routine that touches only your own room is
 * signed here at once with this browser's passkey, and that signature is the approval. */
export function Routines({ me, devices, draft, setDraft }: { me: Me; devices: Device[]; draft: Draft | null; setDraft: (d: Draft | null) => void }) {
  const [listing, setListing] = useState<Listing | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api(me.role).GET("/v1/home/routines");
      if (data) setListing(data);
      else setNote("I couldn't load the routines right now.");
    } catch {
      setNote("I can't reach the server.");
    }
  }, [me.role]);

  useEffect(() => {
    void load();
  }, [load]);

  const why = (error: unknown) => {
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    return typeof detail === "string" ? detail : "That didn't work. Check each step.";
  };

  async function call(run: () => Promise<{ error?: unknown; response: Response }>, done?: string) {
    setNote(null);
    try {
      const { error, response } = await run();
      if (!response.ok) setNote(why(error));
      else if (done) setNote(done);
      await load();
      return response.ok;
    } catch {
      setNote("I can't reach the server.");
      return false;
    }
  }

  const path = (id: string) => ({ params: { path: { routine_id: id } } });

  async function save(d: Draft) {
    setNote(null);
    try {
      const asked = await api(me.role).POST("/v1/home/routines", { body: { definition: clean(d.definition), ...(d.id ? { routine_id: d.id } : {}) } });
      if (!asked.data) return setNote(why(asked.error));
      setDraft(null);
      if (!asked.data.own) setNote("Sent to Approvals. It waits there for 10 minutes; save it again if it lapses.");
      else await sign(asked.data.approval_id);
      await load();
    } catch {
      setNote("I can't reach the server.");
    }
  }

  async function sign(id: string) {
    const waiting = "Not saved yet. It is waiting in Approvals for 10 minutes: approve it there.";
    try {
      const params = { path: { approval_id: id } };
      const ch = await api(me.role).GET("/v1/approvals/{approval_id}/challenge", { params: { ...params, query: { decision: "approve" } } });
      if (!ch.data) return setNote(waiting);
      const credential = await signWithPasskey(ch.data);
      const res = await api(me.role).POST("/v1/approvals/{approval_id}/decision", { params, body: { decision: "approve", proof: { kind: "passkey", credential } } });
      setNote(res.data ? (res.data.approval.result ?? "Saved.") : waiting);
    } catch {
      setNote(waiting); // no passkey in this browser, or the person dismissed it
    }
  }

  const d = draft?.definition;
  const patch = (change: Partial<Def>) => draft && d && setDraft({ ...draft, definition: { ...d, ...change } });
  const trigger = (change: Partial<Trigger>) => d && patch({ trigger: { ...d.trigger, ...change } });
  const step = (i: number, s: Step) => d && patch({ steps: d.steps.map((old, j) => (j === i ? s : old)) });

  return (
    <>
      {note && <p role="status" className="notice">{note}</p>}
      <section className="card routines" aria-label="Routines">
        <span className="caption">Routines</span>
        {listing?.routines.length === 0 && <p className="muted">No routines yet.</p>}
        {listing?.routines.map((r) => (
          <div className="light-head" key={r.id}>
            <button type="button" className="routine" aria-label={`Edit ${r.definition.name}`} onClick={() => setDraft({ id: r.id, definition: r.definition })}>
              <strong>{r.definition.name}</strong>
              <span className="muted">{r.summary.slice(r.definition.name.length + 4)}</span>
            </button>
            <button type="button" className={`toggle${r.enabled ? " on" : ""}`} aria-label={`${r.enabled ? "Turn off" : "Turn on"} ${r.definition.name}`} onClick={() => void call(() => api(me.role).PATCH("/v1/home/routines/{routine_id}", { ...path(r.id), body: { enabled: !r.enabled } }))} />
          </div>
        ))}
        {listing?.waiting.map((w) => (
          <p key={w.approval_id} className="muted">
            Waiting for approval until {new Date(w.expires_at).toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" })}: {w.summary}
          </p>
        ))}
        <p className="muted">A routine that touches shared rooms needs approval first.</p>
      </section>

      {draft && d && (
        <form
          className="card editor"
          aria-label={draft.id ? "Edit routine" : "New routine"}
          onSubmit={(e) => {
            e.preventDefault();
            void save(draft);
          }}
        >
          <h2>{draft.id ? "Edit routine" : "New routine"}</h2>
          <label>
            Name
            <input required maxLength={60} value={d.name} onChange={(e) => patch({ name: e.target.value })} />
          </label>
          <label>
            When
            <select value={d.trigger.type} onChange={(e) => patch({ trigger: { type: e.target.value, at: "22:30", event: e.target.value === "sun" ? "sunset" : "arrive", zone: "Home", minutes_before: 10, offset_minutes: 0 } as Trigger })}>
              {TRIGGERS.map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          {d.trigger.type === "time" && (
            <label>
              Time
              <input type="time" required value={d.trigger.at ?? ""} onChange={(e) => trigger({ at: e.target.value })} />
            </label>
          )}
          {(d.trigger.type === "sun" || d.trigger.type === "zone") && (
            <label>
              Which
              <select value={d.trigger.event ?? ""} onChange={(e) => trigger({ event: e.target.value as Trigger["event"] })}>
                {(d.trigger.type === "sun" ? ["sunrise", "sunset"] : ["arrive", "leave"]).map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
          )}
          {d.trigger.type === "sun" && (
            <label>
              Minutes after (negative is before)
              <input type="number" min={-180} max={180} value={d.trigger.offset_minutes ?? 0} onChange={(e) => trigger({ offset_minutes: Number(e.target.value) })} />
            </label>
          )}
          {d.trigger.type === "zone" && (
            <label>
              Zone
              <input required value={d.trigger.zone ?? ""} onChange={(e) => trigger({ zone: e.target.value })} />
            </label>
          )}
          {(d.trigger.type === "leave_by" || d.trigger.type === "calendar") && (
            <label>
              Minutes before
              <input type="number" min={0} max={180} value={d.trigger.minutes_before ?? 0} onChange={(e) => trigger({ minutes_before: Number(e.target.value) })} />
            </label>
          )}
          {d.trigger.type === "calendar" && (
            <label>
              Words in the event&apos;s title (optional)
              <input value={d.trigger.title ?? ""} onChange={(e) => trigger({ title: e.target.value })} />
            </label>
          )}
          <fieldset>
            <legend>Days</legend>
            {["Every day", "Weekdays", "Weekends", "Pick days"].map((mode) => (
              <label key={mode} className="inline">
                <input type="radio" name="days" checked={daysMode(d.days) === mode} onChange={() => patch({ days: mode === "Every day" ? "every" : mode === "Pick days" ? [0] : SETS[mode as keyof typeof SETS] })} />
                {mode}
              </label>
            ))}
            {daysMode(d.days) === "Pick days" &&
              DAYS.map((name, i) => (
                <label key={name} className="inline">
                  <input
                    type="checkbox"
                    checked={d.days !== "every" && d.days.includes(i)}
                    onChange={(e) => d.days !== "every" && patch({ days: e.target.checked ? [...d.days, i].sort() : d.days.filter((x) => x !== i) })}
                  />
                  {name}
                </label>
              ))}
          </fieldset>
          {d.steps.map((s, i) => (
            <StepFields key={i} n={i + 1} step={s} devices={devices} change={(next) => step(i, next)} remove={d.steps.length > 1 ? () => patch({ steps: d.steps.filter((_, j) => j !== i) }) : undefined} />
          ))}
          <button type="button" disabled={!devices.length || d.steps.length >= 10} onClick={() => patch({ steps: [...d.steps, { device: d.steps.at(-1)?.device ?? devices[0].name, action: "on" }] })}>
            Add a step
          </button>
          <label className="inline">
            <input type="checkbox" checked={d.only_if_home} onChange={(e) => patch({ only_if_home: e.target.checked })} />
            Only if I&apos;m home
          </label>
          <p className="muted">If it touches only your room, saving it is your approval. A routine that touches shared rooms goes to Approvals first.</p>
          <div className="acts">
            {draft.id && (
              <button type="button" onClick={() => void call(() => api(me.role).POST("/v1/home/routines/{routine_id}/run", path(draft.id!)), "Ran it.")}>
                Run now
              </button>
            )}
            <button type="submit" className="primary" disabled={!d.steps.length}>Save</button>
            <button type="button" onClick={() => setDraft(null)}>Cancel</button>
            {draft.id && (
              <button type="button" className="danger" onClick={() => void call(() => api(me.role).DELETE("/v1/home/routines/{routine_id}", path(draft.id!)), "Deleted.").then((ok) => ok && setDraft(null))}>
                Delete routine
              </button>
            )}
          </div>
        </form>
      )}
    </>
  );
}

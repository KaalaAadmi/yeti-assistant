import { useLocalSearchParams, useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View, type KeyboardTypeOptions } from "react-native";
import {
  type components,
  cleanRoutine,
  DAY_MODES,
  DAY_NAMES,
  dayMode,
  daysFor,
  type Draft,
  newDraft,
  type RoutineDef,
  type RoutineStep,
  TRIGGERS,
  triggerOf,
} from "@yeti/api-client";
import { light } from "@yeti/design-tokens";

import { decide, Settled } from "../../src/approvals";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Device = components["schemas"]["DeviceOut"];

function Chips<T extends string | number>({ options, on, pick, prefix = "" }: { options: readonly (readonly [T, string])[]; on: (v: T) => boolean; pick: (v: T) => void; prefix?: string }) {
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
      {options.map(([value, label]) => (
        <Pressable
          key={value}
          accessibilityRole="button"
          accessibilityLabel={`${prefix}${label}`}
          accessibilityState={{ selected: on(value) }}
          onPress={() => pick(value)}
          style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[4], borderRadius: radius.full, backgroundColor: on(value) ? color.accent.primary : color.surface.elevated }}
        >
          <Text style={[ty.small, { color: on(value) ? color.text.onAccent : color.text.primary }]}>{label}</Text>
        </Pressable>
      ))}
    </View>
  );
}

function Field({ label, a11y = label, value, change, keyboard, hint }: { label: string; a11y?: string; value: string; change: (t: string) => void; keyboard?: KeyboardTypeOptions; hint?: string }) {
  return (
    <View style={{ gap: space[1] }}>
      <Text style={ty.muted}>{label}</Text>
      <TextInput
        accessibilityLabel={a11y}
        value={value}
        onChangeText={change}
        keyboardType={keyboard}
        placeholder={hint}
        placeholderTextColor={color.text.muted}
        style={[ty.body, { minHeight: 44, borderRadius: radius.button, backgroundColor: color.bg.raised, paddingHorizontal: space[4] }]}
      />
    </View>
  );
}

/** A number that may be negative: it keeps what was typed, so a lone "-" stays on screen. */
function Signed({ value, change, ...field }: { label: string; value: number; change: (n: number) => void }) {
  const [text, setText] = useState(String(value));
  return <Field {...field} keyboard="numbers-and-punctuation" value={text} change={(t) => { setText(t); change(digits(t) ?? 0); }} />;
}

const card = { gap: space[3], backgroundColor: color.surface.card, borderRadius: radius.card, padding: space[4] };
const digits = (t: string) => (/^-?\d+$/.test(t) ? Number(t) : null);
const BARE = { brightness: null, color: null, temperature: null, over_minutes: null };

function StepCard({ n, step, devices, change, remove }: { n: number; step: RoutineStep; devices: Device[]; change: (s: RoutineStep) => void; remove?: () => void }) {
  const domain = devices.find((d) => d.name === step.device)?.domain;
  const actions = (domain === "light" ? ["on", "off", "set"] : domain === "scene" ? ["on"] : ["on", "off"]) as RoutineStep["action"][];
  const words = { on: "Turn on", off: "Turn off", set: "Set" };
  const num = (v: number | null | undefined) => (v == null ? "" : String(v));
  return (
    <View style={card}>
      <Text style={ty.caption}>STEP {n}</Text>
      <Chips prefix={`Step ${n} `} options={devices.map((d) => [d.name, d.name] as const)} on={(v) => v === step.device} pick={(v) => change({ ...step, ...BARE, device: v, action: "on" })} />
      <Chips prefix={`Step ${n} `} options={actions.map((a) => [a, words[a]] as const)} on={(v) => v === step.action} pick={(v) => change({ ...step, ...(v === "set" ? {} : BARE), action: v })} />
      {step.action === "set" && (
        <>
          <Field label="Brightness %" a11y={`Step ${n} brightness`} keyboard="number-pad" value={num(step.brightness)} change={(t) => change({ ...step, brightness: digits(t) })} />
          <Text style={ty.muted}>Colour</Text>
          <Chips prefix={`Step ${n} `} options={light.swatches.map((s) => [s.css, s.name] as const)} on={(v) => v === step.color} pick={(v) => change({ ...step, color: step.color === v ? null : v, temperature: null })} />
          <Field label="White (K), 2500 to 6500" a11y={`Step ${n} white`} keyboard="number-pad" value={num(step.temperature)} change={(t) => change({ ...step, temperature: digits(t), color: null })} />
          <Field label="Fade over (minutes)" a11y={`Step ${n} fade`} keyboard="number-pad" value={num(step.over_minutes)} change={(t) => change({ ...step, over_minutes: digits(t) })} />
        </>
      )}
      <Field label="At a later time (optional)" a11y={`Step ${n} at a later time`} hint="00:00" keyboard="numbers-and-punctuation" value={step.at ?? ""} change={(t) => change({ ...step, at: t || null })} />
      {remove && <Button title="Remove step" accessibilityLabel={`Remove step ${n}`} tone="secondary" onPress={remove} />}
    </View>
  );
}

export default function Routine() {
  const { api } = useSession();
  const router = useRouter();
  const { id, device, level, t, asked } = useLocalSearchParams<{ id?: string; device?: string; level?: string; t?: string; asked?: string }>();
  const [draft, setDraft] = useState<Draft | null>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [picking, setPicking] = useState(false); // days chosen one by one may look like "Weekdays"

  // The screen stays mounted as a hidden tab, so each visit (`t`) starts a fresh draft.
  useEffect(() => {
    setDraft(null);
    setNote(null);
    setPicking(false);
    void (async () => {
      try {
        const [rooms, listing] = await Promise.all([api.GET("/v1/home/rooms"), api.GET("/v1/home/routines")]);
        setDevices((rooms.data ?? []).flatMap((r) => r.devices.filter((d) => ["light", "switch", "scene"].includes(d.domain))));
        const found = listing.data?.routines.find((r) => r.id === id);
        if (asked) setDraft(JSON.parse(asked)); // handed over by a chat card
        else if (found) setDraft({ id: found.id, definition: found.definition });
        else if (id) setNote("That routine is gone.");
        else setDraft(newDraft(device ? [{ device, action: "set", brightness: Number(level) || 100 }] : []));
      } catch {
        setNote("I can't reach YETI right now. Is core running?");
      }
    })();
  }, [api, id, device, level, t, asked]);

  const back = (said?: string) => router.navigate({ pathname: "/routines", params: { note: said ?? "" } });
  const why = (error: unknown) => {
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    return typeof detail === "string" ? detail : "That didn't work. Check the times and each step.";
  };

  async function save(d: Draft) {
    setNote(null);
    try {
      const definition = cleanRoutine(d.definition);
      let asked = await api.POST("/v1/home/routines", { body: { definition, ...(d.id ? { routine_id: d.id } : {}) } });
      // A card that lapsed leaves nothing behind for its id, so it is asked for afresh.
      if (d.unsaved && asked.response.status === 404) asked = await api.POST("/v1/home/routines", { body: { definition } });
      if (!asked.data) return setNote(why(asked.error));
      if (!asked.data.own) return back("Sent to Approvals. It waits there for a day; save it again if it lapses.");
      try {
        back((await decide(api, "approval", asked.data.approval_id, "approve")) || "Saved.");
      } catch (e) {
        back(e instanceof Settled ? e.message : "Not saved yet. It is waiting in Approvals for 10 minutes: approve it there.");
      }
    } catch {
      setNote("Could not reach the server.");
    }
  }

  async function call(run: () => Promise<{ data?: unknown; error?: unknown; response: Response }>, done: (data?: unknown) => void) {
    setNote(null);
    try {
      const { data, error, response } = await run();
      if (response.ok) done(data);
      else setNote(why(error));
    } catch {
      setNote("Could not reach the server.");
    }
  }

  const d = draft?.definition;
  const mode = d && (picking ? "Pick days" : dayMode(d.days));
  const patch = (change: Partial<RoutineDef>) => draft && d && setDraft({ ...draft, definition: { ...d, ...change } });
  const trigger = (change: Partial<RoutineDef["trigger"]>) => d && patch({ trigger: { ...d.trigger, ...change } });
  const path = (rid: string) => ({ params: { path: { routine_id: rid } } });

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Routines" onPress={() => back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          {id && !asked ? "Edit routine" : "New routine"}
        </Text>
      </View>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }} keyboardShouldPersistTaps="handled">
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
        {draft && d && (
          <>
            <Field label="Name" value={d.name} change={(name) => patch({ name })} hint="Wind down" />
            <View style={card}>
              <Text style={ty.caption}>WHEN</Text>
              <Chips options={TRIGGERS} on={(v) => v === d.trigger.type} pick={(v) => patch({ trigger: triggerOf(v) })} />
              {d.trigger.type === "time" && <Field label="Time" hint="22:30" keyboard="numbers-and-punctuation" value={d.trigger.at ?? ""} change={(at) => trigger({ at })} />}
              {d.trigger.type === "sun" && (
                <>
                  <Chips options={[["sunrise", "Sunrise"], ["sunset", "Sunset"]] as const} on={(v) => v === d.trigger.event} pick={(event) => trigger({ event })} />
                  <Signed label="Minutes after (negative is before)" value={d.trigger.offset_minutes ?? 0} change={(n) => trigger({ offset_minutes: n })} />
                </>
              )}
              {d.trigger.type === "zone" && (
                <>
                  <Chips options={[["arrive", "Arrive"], ["leave", "Leave"]] as const} on={(v) => v === d.trigger.event} pick={(event) => trigger({ event })} />
                  <Field label="Zone" value={d.trigger.zone ?? ""} change={(zone) => trigger({ zone })} />
                </>
              )}
              {(d.trigger.type === "leave_by" || d.trigger.type === "calendar") && (
                <Field label="Minutes before" keyboard="number-pad" value={String(d.trigger.minutes_before ?? 0)} change={(x) => trigger({ minutes_before: digits(x) ?? 0 })} />
              )}
              {d.trigger.type === "calendar" && <Field label="Words in the event's title (optional)" value={d.trigger.title ?? ""} change={(title) => trigger({ title })} />}
              <Chips options={DAY_MODES.map((m) => [m, m] as const)} on={(v) => v === mode} pick={(v) => { setPicking(v === "Pick days"); patch({ days: v === "Pick days" && d.days !== "every" ? d.days : daysFor(v) }); }} />
              {mode === "Pick days" && (
                <Chips
                  options={DAY_NAMES.map((name, i) => [i, name] as const)}
                  on={(i) => d.days !== "every" && d.days.includes(i)}
                  pick={(i) => d.days !== "every" && patch({ days: d.days.includes(i) ? d.days.filter((x) => x !== i) : [...d.days, i].sort() })}
                />
              )}
            </View>
            {d.steps.map((s, i) => (
              <StepCard
                key={i}
                n={i + 1}
                step={s}
                devices={devices}
                change={(next) => patch({ steps: d.steps.map((old, j) => (j === i ? next : old)) })}
                remove={d.steps.length > 1 ? () => patch({ steps: d.steps.filter((_, j) => j !== i) }) : undefined}
              />
            ))}
            <Button title="Add a step" tone="secondary" disabled={!devices.length || d.steps.length >= 10} onPress={() => patch({ steps: [...d.steps, { device: d.steps.at(-1)?.device ?? devices[0].name, action: "on" }] })} />
            <Chips options={[["home", "Only if I'm home"]] as const} on={() => d.only_if_home} pick={() => patch({ only_if_home: !d.only_if_home })} />
            <Text style={ty.muted}>If it touches only your room, saving it is your approval. A routine that touches shared rooms goes to Approvals first.</Text>
            {draft.id && !draft.unsaved && <Button title="Run now" tone="secondary" onPress={() => void call(() => api.POST("/v1/home/routines/{routine_id}/run", path(draft.id!)), (data) => setNote((data as { demo?: boolean })?.demo ? "Ran it. (demo data)" : "Ran it."))} />}
            <Button title="Save" disabled={!d.name || !d.steps.length} onPress={() => void save(draft)} />
            {draft.id && !draft.unsaved && <Button title="Delete routine" tone="secondary" onPress={() => void call(() => api.DELETE("/v1/home/routines/{routine_id}", path(draft.id!)), () => back("Deleted."))} />}
          </>
        )}
      </ScrollView>
    </Screen>
  );
}

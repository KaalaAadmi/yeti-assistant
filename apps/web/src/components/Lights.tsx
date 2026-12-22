"use client";

import { Lock, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { type components, type Draft, newDraft } from "@yeti/api-client";
import { light } from "@yeti/design-tokens";
import type { Me } from "@/session";
import { Routines } from "@/components/Routines";

type Room = components["schemas"]["RoomOut"];
type Device = components["schemas"]["DeviceOut"];
type Change = { brightness?: number; color?: string; temperature?: number };

/** One light: on or off, brightness, colour swatches, warm to cool and the presets. Home Assistant
 * reports no colour, so only what was picked here is marked. */
function LightPanel({ d, room, isPrivate, act, routine }: { d: Device; room: string; isPrivate: boolean; act: (action: string, name: string, change?: Change) => void; routine: (level: number) => void }) {
  const [mode, setMode] = useState<"Colour" | "White">("Colour");
  const [level, setLevel] = useState(d.brightness ?? 100);
  const [temp, setTemp] = useState(2700);
  const [picked, setPicked] = useState<string | null>(null);
  const on = d.state === "on";
  useEffect(() => {
    if (d.brightness != null) setLevel(d.brightness);
  }, [d.brightness]);

  const set = (change: Change) => act("light_set", d.name, change);
  // Sent when the thumb is let go (or an arrow key is), not for every step of the drag.
  const slider = (label: string, value: number, min: number, max: number, step: number, move: (n: number) => void, send: () => void, className?: string) => (
    <input
      type="range"
      className={className}
      aria-label={label}
      min={min}
      max={max}
      step={step}
      value={value}
      onChange={(e) => move(Number(e.target.value))}
      onPointerUp={send}
      onKeyUp={(e) => /^(Arrow|Home|End|Page)/.test(e.key) && send()} // not Tab: that only arrives
    />
  );

  return (
    <section className="card light" aria-label={d.name}>
      <div className="light-head">
        <h2>{d.name}</h2>
        <span className={isPrivate ? "chip private" : "chip"}>
          {isPrivate && <Lock size={14} aria-hidden="true" />} {isPrivate ? `${room} · private` : room}
        </span>
        <button type="button" className={`toggle${on ? " on" : ""}`} onClick={() => act(on ? "turn_off" : "turn_on", d.name)} aria-label={`${on ? "Turn off" : "Turn on"} ${d.name}`} />
      </div>
      <label>
        Brightness · {level}%
        {slider("Brightness", level, 1, 100, 1, setLevel, () => set({ brightness: level }))}
      </label>
      <div className="tabs" role="tablist">
        {(["Colour", "White"] as const).map((m) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}>
            {m}
          </button>
        ))}
      </div>
      {mode === "Colour" ? (
        <div className="swatches">
          {light.swatches.map((s) => (
            <button
              key={s.css}
              type="button"
              className="swatch"
              style={{ background: s.hex }}
              aria-label={s.name}
              aria-pressed={picked === s.css}
              onClick={() => {
                setPicked(s.css);
                set({ color: s.css });
              }}
            />
          ))}
        </div>
      ) : (
        <label>
          Warm to cool · {temp} K
          {slider("Warm to cool", temp, 2500, 6500, 100, setTemp, () => set({ temperature: temp }), "warmth")}
        </label>
      )}
      <div className="acts">
        {light.presets.map((p) => (
          <button
            key={p.name}
            type="button"
            className="chip"
            onClick={() => {
              setTemp(p.temperature);
              setLevel(p.brightness);
              setPicked(null);
              set({ temperature: p.temperature, brightness: p.brightness });
            }}
          >
            {p.name}
          </button>
        ))}
      </div>
      <button type="button" aria-label={`Make a routine with ${d.name}`} onClick={() => routine(level)}>
        Make a routine with this light
      </button>
    </section>
  );
}

export function Lights({ me, edit = null }: { me: Me; edit?: Draft | null }) {
  const [rooms, setRooms] = useState<Room[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [draft, setDraft] = useState<Draft | null>(edit);

  const load = useCallback(async () => {
    try {
      const { data } = await api(me.role).GET("/v1/home/rooms");
      if (data) setRooms(data);
      else setNote("I couldn't load the lights right now.");
    } catch {
      setNote("I can't reach the server.");
    }
  }, [me.role]);

  useEffect(() => {
    void load();
  }, [load]);

  async function act(action: string, name: string, change?: Change) {
    setNote(null);
    try {
      const { error, response } = await api(me.role).POST("/v1/home/actions", { body: { action, name, ...change } });
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      if (!response.ok) setNote(typeof detail === "string" ? detail : "That didn't work.");
      await load();
    } catch {
      setNote("I can't reach the server.");
    }
  }

  const devices = (rooms ?? []).flatMap((r) => r.devices.filter((d) => ["light", "switch", "scene"].includes(d.domain)));
  const lights = (rooms ?? []).flatMap((r) => r.devices.filter((d) => d.domain === "light").map((d) => ({ d, room: r })));
  return (
    <section className="wide">
      <div className="page-head">
        <div>
          <h1>Lights and routines</h1>
          <p className="muted">The lights you may control, through Home Assistant, and the routines YETI runs.</p>
        </div>
        <button type="button" className="primary" onClick={() => setDraft(newDraft())}>
          <Plus size={16} aria-hidden="true" /> New routine
        </button>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      <div className="list-grid">
        <div className="stack">
          {rooms && lights.length === 0 && <p className="muted">No lights you can control.</p>}
          {lights.map(({ d, room }) => (
            <LightPanel
              key={d.name}
              d={d}
              room={room.name}
              isPrivate={!!room.private_to}
              act={act}
              routine={(brightness) => setDraft(newDraft([{ device: d.name, action: "set", brightness }]))}
            />
          ))}
        </div>
        <div className="stack">
          <Routines me={me} devices={devices} draft={draft} setDraft={setDraft} />
        </div>
      </div>
    </section>
  );
}

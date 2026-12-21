"use client";

import { House, Lightbulb, Lock, Power, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type RoomData = components["schemas"]["RoomOut"];
type Device = components["schemas"]["DeviceOut"];

interface Person {
  id: string;
  display_name: string;
}

// The people route is typed as free-form objects in the schema, so each row is checked, not cast.
const toPeople = (rows: unknown): Person[] =>
  Array.isArray(rows)
    ? rows.flatMap((r) => (r && typeof r.id === "string" && typeof r.display_name === "string" ? [{ id: r.id, display_name: r.display_name }] : []))
    : [];
const textOf = (body: unknown, key: "text" | "detail") => {
  const v = typeof body === "object" && body !== null ? Object.entries(body).find(([k]) => k === key)?.[1] : undefined;
  return typeof v === "string" ? v : undefined;
};

const ICON: Record<string, typeof Power> = { light: Lightbulb, lock: Lock, cover: House, alarm_control_panel: ShieldCheck };
// A scene or a script has no state worth reading ("scening"): the row says what it is.
const stateText = (d: Device) => (d.domain === "scene" ? "Scene" : d.domain === "script" ? "Script" : d.state.charAt(0).toUpperCase() + d.state.slice(1));

export function Home({ me }: { me: Me }) {
  const [rooms, setRooms] = useState<RoomData[] | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [myId, setMyId] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await api(me.role).GET("/v1/home/rooms");
      if (data) setRooms(data);
      else setNote("I couldn't load the rooms right now.");
    } catch {
      setNote("I can't reach Home Assistant right now.");
    }
  }, [me.role]);

  const loadPeople = useCallback(async () => {
    try {
      const client = api(me.role);
      const [who, list] = await Promise.all([client.GET("/v1/me"), client.GET("/v1/home/people")]);
      if (who.data) setMyId(who.data.id);
      if (list.data) setPeople(toPeople(list.data));
    } catch {
      // The list is only for the editing controls: without it they stay hidden.
    }
  }, [me.role]);

  useEffect(() => {
    void load();
    void loadPeople();
    const interval = setInterval(() => void load(), 5000);
    return () => clearInterval(interval);
  }, [load, loadPeople]);

  async function act(action: string, name: string) {
    setLoading(true);
    setNote(null);
    try {
      const { data, error, response } = await api(me.role).POST("/v1/home/actions", { body: { action, name } });
      // for a lock, a garage close or an arm the text says it is waiting for Arnav
      setNote(response.ok ? textOf(data, "text") ?? null : textOf(error, "detail") ?? "Action refused or failed.");
      await load();
    } catch {
      setNote("I couldn't reach the server.");
    } finally {
      setLoading(false);
    }
  }

  async function updatePrivacy(roomId: string, privateTo: string | null) {
    try {
      const { response } = await api(me.role).PATCH("/v1/home/rooms/{room_id}", { params: { path: { room_id: roomId } }, body: { private_to: privateTo || null } });
      if (!response.ok) setNote("Could not update room privacy.");
      await load();
    } catch {
      setNote("Could not reach the server.");
    }
  }

  async function changeAccess(roomId: string, personId: string, add: boolean) {
    try {
      const client = api(me.role);
      const { response } = add
        ? await client.PUT("/v1/home/rooms/{room_id}/access", { params: { path: { room_id: roomId } }, body: { user_id: personId } })
        : await client.DELETE("/v1/home/rooms/{room_id}/access/{person_id}", { params: { path: { room_id: roomId, person_id: personId } } });
      if (!response.ok) setNote("Could not change who is in the room.");
      await load();
    } catch {
      setNote("Could not reach the server.");
    }
  }

  const nameOf = (id: string) => people.find((p) => p.id === id)?.display_name ?? "Someone";

  // A light or a switch is one toggle that does the opposite of its state.
  const control = (d: Device) => {
    const run = (action: string, label: string, text: string, icon?: boolean) => (
      <button type="button" disabled={loading} onClick={() => void act(action, d.name)} aria-label={`${label} ${d.name}`}>
        {icon && <Lock size={16} />} {text}
      </button>
    );
    if (d.domain === "light" || d.domain === "switch") {
      const on = d.state === "on";
      return (
        <button
          type="button"
          className={`toggle${on ? " on" : ""}`}
          disabled={loading}
          onClick={() => void act(on ? "turn_off" : "turn_on", d.name)}
          aria-label={`${on ? "Turn off" : "Turn on"} ${d.name}`}
        />
      );
    }
    if (d.domain === "scene") return run("set_scene", "Activate", "Activate");
    if (d.domain === "script") return run("turn_on", "Run", "Run");
    if (d.domain === "lock") return run("lock", "Lock", "Lock", true);
    if (d.domain === "alarm_control_panel") return run("arm", "Arm", "Arm");
    if (d.domain === "cover") return run("turn_off", "Close", "Close");
    return null;
  };

  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Home</h1>
          <p className="muted">Devices exposed to YETI through Home Assistant.</p>
        </div>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      {rooms === null && <p>Loading rooms...</p>}
      {rooms && rooms.length === 0 && <p>No rooms accessible to you.</p>}
      <div className="list-grid">
        {rooms?.map((room) => {
          const access = room.access ?? [];
          const lockAsks = me.role !== "owner" && room.devices.some((d) => d.domain === "lock");
          return (
            <div key={room.id} className="card">
              <h2>
                <span>{room.name}</span>
                {room.private_to && (
                  <span className="chip private">
                    <Lock size={14} /> Private to {[room.private_to, ...access].map(nameOf).join(", ")}
                  </span>
                )}
                {lockAsks && !room.private_to && <span className="chip warn-chip"><ShieldCheck size={14} /> Lock asks for approval</span>}
              </h2>

              {me.role === "owner" && room.id !== "global" && (
                <label className="room-admin">
                  Room privacy:{" "}
                  <select value={room.private_to ?? ""} onChange={(e) => void updatePrivacy(room.id, e.target.value || null)}>
                    <option value="">Shared with house</option>
                    {people.map((p) => (
                      <option key={p.id} value={p.id}>
                        Private to {p.display_name}
                      </option>
                    ))}
                  </select>
                </label>
              )}

              {room.private_to && (me.role === "owner" || room.private_to === myId) && (
                <p className="room-admin">
                  Also in this room: {access.length === 0 && <span className="muted">nobody</span>}
                  {access.map((id) => (
                    <span key={id} className="chip">
                      {nameOf(id)}
                      <button type="button" className="icon" onClick={() => void changeAccess(room.id, id, false)} aria-label={`Remove ${nameOf(id)} from ${room.name}`}>
                        Remove
                      </button>
                    </span>
                  ))}{" "}
                  <select aria-label={`Add someone to ${room.name}`} value="" onChange={(e) => e.target.value && void changeAccess(room.id, e.target.value, true)}>
                    <option value="">Add someone…</option>
                    {people
                      .filter((p) => p.id !== room.private_to && !access.includes(p.id))
                      .map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.display_name}
                        </option>
                      ))}
                  </select>
                </p>
              )}

              {room.devices.length === 0 ? (
                <p className="muted">No devices in this room.</p>
              ) : (
                <div className="rows">
                  {room.devices.map((d) => {
                    const Icon = ICON[d.domain] ?? Power;
                    return (
                      <div key={d.name} className={`row${d.state === "off" ? " off" : ""}`}>
                        <Icon size={18} />
                        <div className="grow">
                          <div>{d.name}</div>
                          <div className="muted">{stateText(d)}</div>
                        </div>
                        {control(d)}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <p className="muted">Unlocking, opening the garage and disarming are never offered. A private room is hidden from everyone without access.</p>
    </section>
  );
}

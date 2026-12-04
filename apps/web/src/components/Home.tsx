"use client";

import { useCallback, useEffect, useState } from "react";

import { CORE_URL } from "@/api/client";
import type { Me } from "@/session";

export interface Device {
  name: string;
  domain: string;
  state: string;
  area: string;
  ha_area_id?: string;
}

export interface RoomData {
  id: string;
  ha_area_id: string;
  name: string;
  private_to: string | null;
  access?: string[];
  devices: Device[];
}

interface Person {
  id: string;
  display_name: string;
  role: string;
}

export function Home({ me }: { me: Me }) {
  const [rooms, setRooms] = useState<RoomData[] | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [myId, setMyId] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await fetch(`${CORE_URL}/v1/home/rooms`, {
        headers: { "X-Dev-User": me.role },
      });
      if (res.ok) {
        const data = await res.json();
        setRooms(data);
      } else {
        setNote("I couldn't load the rooms right now.");
      }
    } catch {
      setNote("I can't reach Home Assistant right now.");
    }
  }, [me.role]);

  const loadPeople = useCallback(async () => {
    try {
      const headers = { "X-Dev-User": me.role };
      const [who, list] = await Promise.all([
        fetch(`${CORE_URL}/v1/me`, { headers }),
        fetch(`${CORE_URL}/v1/home/people`, { headers }),
      ]);
      if (who.ok) setMyId((await who.json()).id);
      if (list.ok) setPeople(await list.json());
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
      const res = await fetch(`${CORE_URL}/v1/home/actions`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-Dev-User": me.role,
        },
        body: JSON.stringify({ action, name }),
      });
      const data = await res.json();
      if (!res.ok) {
        setNote(data.detail ?? "Action refused or failed.");
      } else {
        setNote(data.text); // for a lock, a garage close or an arm this says it is waiting for Arnav
      }
      await load();
    } catch {
      setNote("I couldn't reach the server.");
    } finally {
      setLoading(false);
    }
  }

  async function updatePrivacy(roomId: string, privateTo: string | null) {
    try {
      const res = await fetch(`${CORE_URL}/v1/home/rooms/${roomId}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-Dev-User": me.role,
        },
        body: JSON.stringify({ private_to: privateTo || null }),
      });
      if (!res.ok) {
        setNote("Could not update room privacy.");
      }
      await load();
    } catch {
      setNote("Could not reach the server.");
    }
  }

  async function changeAccess(roomId: string, personId: string, add: boolean) {
    try {
      const res = await fetch(
        add
          ? `${CORE_URL}/v1/home/rooms/${roomId}/access`
          : `${CORE_URL}/v1/home/rooms/${roomId}/access/${personId}`,
        {
          method: add ? "PUT" : "DELETE",
          headers: { "Content-Type": "application/json", "X-Dev-User": me.role },
          body: add ? JSON.stringify({ user_id: personId }) : undefined,
        },
      );
      if (!res.ok) setNote("Could not change who is in the room.");
      await load();
    } catch {
      setNote("Could not reach the server.");
    }
  }

  const nameOf = (id: string) => people.find((p) => p.id === id)?.display_name ?? "Someone";

  return (
    <section>
      <h1>Home</h1>
      {note && <p role="status">{note}</p>}
      {rooms === null && <p>Loading rooms...</p>}
      {rooms && rooms.length === 0 && <p>No rooms accessible to you.</p>}
      {rooms &&
        rooms.map((room) => (
          <div key={room.id} style={{ marginBottom: "1.5rem" }}>
            <h2>
              {room.name}{" "}
              {room.private_to && (
                <span className="muted">
                  (Private:{" "}
                  {people.find((p) => p.id === room.private_to)?.display_name ?? "Assigned"}
                  )
                </span>
              )}
            </h2>

            {me.role === "owner" && room.id !== "global" && (
              <p style={{ fontSize: "0.9rem" }}>
                <label>
                  Room privacy:{" "}
                  <select
                    value={room.private_to ?? ""}
                    onChange={(e) => void updatePrivacy(room.id, e.target.value || null)}
                  >
                    <option value="">Shared with house</option>
                    {people.map((p) => (
                      <option key={p.id} value={p.id}>
                        Private to {p.display_name}
                      </option>
                    ))}
                  </select>
                </label>
              </p>
            )}

            {room.private_to && (me.role === "owner" || room.private_to === myId) && (
              <p style={{ fontSize: "0.9rem" }}>
                Also in this room:{" "}
                {(room.access ?? []).length === 0 && <span className="muted">nobody</span>}
                {(room.access ?? []).map((id) => (
                  <span key={id} style={{ marginRight: "0.5rem" }}>
                    {nameOf(id)}{" "}
                    <button
                      type="button"
                      onClick={() => void changeAccess(room.id, id, false)}
                      aria-label={`Remove ${nameOf(id)} from ${room.name}`}
                    >
                      Remove
                    </button>
                  </span>
                ))}
                <select
                  aria-label={`Add someone to ${room.name}`}
                  value=""
                  onChange={(e) => e.target.value && void changeAccess(room.id, e.target.value, true)}
                >
                  <option value="">Add someone…</option>
                  {people
                    .filter((p) => p.id !== room.private_to && !(room.access ?? []).includes(p.id))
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
              <ul>
                {room.devices.map((d) => (
                  <li key={d.name} style={{ margin: "0.5rem 0" }}>
                    <strong>{d.name}</strong>{" "}
                    <span className="muted">({d.domain}, {d.state})</span>{" "}
                    {d.domain === "light" && (
                      <>
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => void act("turn_on", d.name)}
                          aria-label={`Turn on ${d.name}`}
                        >
                          On
                        </button>{" "}
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => void act("turn_off", d.name)}
                          aria-label={`Turn off ${d.name}`}
                        >
                          Off
                        </button>
                      </>
                    )}
                    {d.domain === "switch" && (
                      <>
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => void act("turn_on", d.name)}
                          aria-label={`Turn on ${d.name}`}
                        >
                          On
                        </button>{" "}
                        <button
                          type="button"
                          disabled={loading}
                          onClick={() => void act("turn_off", d.name)}
                          aria-label={`Turn off ${d.name}`}
                        >
                          Off
                        </button>
                      </>
                    )}
                    {d.domain === "scene" && (
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void act("set_scene", d.name)}
                        aria-label={`Activate ${d.name}`}
                      >
                        Activate
                      </button>
                    )}
                    {d.domain === "script" && (
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void act("turn_on", d.name)}
                        aria-label={`Run ${d.name}`}
                      >
                        Run
                      </button>
                    )}
                    {d.domain === "lock" && (
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void act("lock", d.name)}
                        aria-label={`Lock ${d.name}`}
                      >
                        Lock
                      </button>
                    )}
                    {d.domain === "alarm_control_panel" && (
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void act("arm", d.name)}
                        aria-label={`Arm ${d.name}`}
                      >
                        Arm
                      </button>
                    )}
                    {d.domain === "cover" && (
                      <button
                        type="button"
                        disabled={loading}
                        onClick={() => void act("turn_off", d.name)}
                        aria-label={`Close ${d.name}`}
                      >
                        Close
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        ))}
    </section>
  );
}

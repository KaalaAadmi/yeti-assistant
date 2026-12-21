"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Person = components["schemas"]["PersonOut"];
type Removed = components["schemas"]["RemovedPerson"];
type Block = components["schemas"]["DiscordBlock"];
type Role = "partner" | "flatmate" | "guest";
type Device = { id: string; platform: string; person: string; yours: boolean; status?: string };
const GRANTS = ["shared_calendar", "shared_lists", "shared_notes", "house_routines", "house_devices"] as const;

export function People({ me }: { me: Me }) {
  const [rows, setRows] = useState<Person[] | null>(null);
  const [removed, setRemoved] = useState<Removed[]>([]);
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [devices, setDevices] = useState<Device[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("flatmate");
  // One key per form fill, so a double click or retry adds one person.
  const [key, setKey] = useState(() => crypto.randomUUID());

  const load = useCallback(async () => {
    const [people, waiting, blocked, devs] = await Promise.all([
      api(me.role).GET("/v1/people"),
      api(me.role).GET("/v1/people/removed"),
      api(me.role).GET("/v1/people/discord-blocks"),
      api(me.role).GET("/v1/devices"),
    ]);
    if (people.data && waiting.data && blocked.data) {
      setRows(people.data);
      setRemoved(waiting.data);
      setBlocks(blocked.data);
      if (devs.data) setDevices(devs.data as Device[]);
    } else setNote("Something went wrong on the server. Please try again.");
  }, [me.role]);

  useEffect(() => {
    if (me.role === "owner") void load();
  }, [load, me.role]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    const { data } = await api(me.role).POST("/v1/people", {
      params: { header: { "idempotency-key": key } },
      body: { display_name: name, role, grants: [] },
    });
    setNote(data ? `Added ${data.display_name}.` : "Could not add that person.");
    if (data) {
      setName("");
      setKey(crypto.randomUUID());
    }
    await load();
  }

  async function toggle(p: Person, grant: (typeof GRANTS)[number]) {
    const grants = p.grants.includes(grant) ? p.grants.filter((g) => g !== grant) : [...p.grants, grant];
    await api(me.role).PATCH("/v1/people/{person_id}", {
      params: { path: { person_id: p.id } },
      body: { grants: grants as (typeof GRANTS)[number][] },
    });
    await load();
  }

  async function remove(p: Person) {
    if (!window.confirm(`Remove ${p.display_name}? Their data is deleted in 7 days. You can undo until then.`)) return;
    await api(me.role).DELETE("/v1/people/{person_id}", { params: { path: { person_id: p.id } } });
    await load();
  }

  async function unlink(p: Person) {
    const { response } = await api(me.role).DELETE("/v1/people/{person_id}/discord", { params: { path: { person_id: p.id } } });
    setNote(response.ok ? `${p.display_name}'s Discord is unlinked.` : "I couldn't unlink that.");
    await load();
  }

  async function allow(b: Block) {
    const { response } = await api(me.role).DELETE("/v1/people/discord-blocks/{discord_id}", { params: { path: { discord_id: b.discord_id } } });
    setNote(response.ok ? `${b.discord_name || "That account"} can ask to link again.` : "I couldn't clear that.");
    await load();
  }

  async function undo(p: Removed) {
    const { response } = await api(me.role).POST("/v1/people/{person_id}/restore", { params: { path: { person_id: p.id } } });
    setNote(response.ok ? `${p.display_name} is back.` : "I couldn't undo that.");
    await load();
  }

  async function removeDevice(id: string) {
    const { response } = await api(me.role).DELETE("/v1/devices/{device_id}", { params: { path: { device_id: id } } });
    if (response.ok) {
      setNote("Phone removed.");
      await load();
    } else setNote("I couldn't remove that phone.");
  }

  if (me.role !== "owner") return <p role="alert">Only the owner can see this page.</p>;
  return (
    <section>
      <h1>People</h1>
      {note && <p role="status">{note}</p>}
      <form onSubmit={(e) => void add(e)}>
        <input aria-label="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as Role)}>
          <option value="partner">partner</option>
          <option value="flatmate">flatmate</option>
          <option value="guest">guest</option>
        </select>
        <button type="submit">Add person</button>
      </form>
      <table>
        <thead>
          <tr><th>Name</th><th>Role</th><th>Discord</th><th>Can approve</th><th /></tr>
        </thead>
        <tbody>
          {(rows ?? []).map((p) => (
            <tr key={p.id}>
              <td>{p.display_name}</td>
              <td>{p.role}</td>
              <td>
                {p.role === "owner" ? "set in settings" : p.discord_linked ? (
                  <>linked <button onClick={() => void unlink(p)} aria-label={`Unlink ${p.display_name}'s Discord`}>Unlink</button></>
                ) : "not linked"}
              </td>
              <td>
                {p.role === "owner" ? "everything" : GRANTS.map((g) => (
                  <label key={g}>
                    <input type="checkbox" checked={p.grants.includes(g)} onChange={() => void toggle(p, g)} /> {g}{" "}
                  </label>
                ))}
              </td>
              <td>{p.role !== "owner" && <button onClick={() => void remove(p)}>Remove</button>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {devices.length > 0 && (
        <>
          <h2>Registered phones for approvals</h2>
          <ul>
            {devices.map((d) => (
              <li key={d.id}>
                <strong>{d.person}</strong>: {d.platform.toUpperCase()} ({d.status === "pending" ? "waiting for approval" : "active"}){" "}
                <button onClick={() => void removeDevice(d.id)} aria-label={`Remove phone for ${d.person}`}>Remove phone</button>
              </li>
            ))}
          </ul>
        </>
      )}
      {blocks.length > 0 && (
        <>
          <h2>Blocked Discord accounts</h2>
          <p className="muted">Each was declined three times and can't ask to link until you allow it.</p>
          <ul>
            {blocks.map((b) => (
              <li key={b.discord_id}>
                {b.discord_name || b.discord_id} <span className="muted">declined {b.rejections} times</span>{" "}
                <button onClick={() => void allow(b)} aria-label={`Allow ${b.discord_name || b.discord_id} to ask again`}>Allow</button>
              </li>
            ))}
          </ul>
        </>
      )}
      {removed.length > 0 && (
        <>
          <h2>Removed</h2>
          <ul>
            {removed.map((p) => (
              <li key={p.id}>
                {p.display_name} <span className="muted">deleted on {new Date(p.deletes_at).toLocaleDateString()}</span>{" "}
                <button onClick={() => void undo(p)} aria-label={`Undo removing ${p.display_name}`}>Undo</button>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Person = components["schemas"]["PersonOut"];
type Removed = components["schemas"]["RemovedPerson"];
type Block = components["schemas"]["DiscordBlock"];
type Role = "partner" | "flatmate" | "guest";
type Device = components["schemas"]["PhoneOut"];
const GRANTS = ["shared_calendar", "shared_lists", "shared_notes", "house_routines", "house_devices"] as const;
const GRANT: Record<(typeof GRANTS)[number], string> = { shared_calendar: "Calendar", shared_lists: "Lists", shared_notes: "Notes", house_routines: "Routines", house_devices: "Devices" };
export const PHONE = { ios: "iPhone", android: "Android" };
const word = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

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
      if (devs.data) setDevices(devs.data);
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
      body: { grants: GRANTS.filter((g) => grants.includes(g)) },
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
  // shortcut: matched by name, as PhoneOut carries no user id; add one if two people ever share a name
  const phonesOf = (p: Person) => devices.filter((d) => d.person === p.display_name).map((d) => PHONE[d.platform]).join(" · ") || "No phone";
  return (
    <section className="people">
      <div className="page-head">
        <div>
          <h1>People</h1>
          <p className="muted">Who lives here, what they can use and how YETI can reach them.</p>
        </div>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      <form className="card add-row" onSubmit={(e) => void add(e)}>
        <input aria-label="Name" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} required />
        <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value === "partner" || e.target.value === "guest" ? e.target.value : "flatmate")}>
          <option value="partner">Partner</option>
          <option value="flatmate">Flatmate</option>
          <option value="guest">Guest</option>
        </select>
        <button type="submit">Add person</button>
      </form>
      <div className="card table-card">
        <table>
          <thead>
            <tr><th>Person</th><th>Role</th><th>Devices</th><th>Discord</th><th>Can approve</th><th /></tr>
          </thead>
          <tbody>
            {(rows ?? []).map((p) => (
              <tr key={p.id}>
                <td><span className="person"><span className="avatar" aria-hidden="true">{p.display_name.slice(0, 1)}</span>{p.display_name}</span></td>
                <td><span className="chip">{word(p.role)}</span></td>
                <td>{phonesOf(p)}</td>
                <td>
                  {p.role === "owner" ? "Set in settings" : p.discord_linked ? (
                    <>
                      <code>{p.discord_name || "Linked"}</code>{" "}
                      <button onClick={() => void unlink(p)} aria-label={`Unlink ${p.display_name}'s Discord`}>Unlink</button>
                    </>
                  ) : "Not linked"}
                </td>
                <td>
                  {p.role === "owner" ? "Everything" : (
                    <div className="grants">
                      {GRANTS.map((g) => (
                        <label key={g}>
                          <input type="checkbox" checked={p.grants.includes(g)} onChange={() => void toggle(p, g)} /> {GRANT[g]}
                        </label>
                      ))}
                    </div>
                  )}
                </td>
                <td>{p.role !== "owner" && <button className="danger" onClick={() => void remove(p)}>Remove</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {devices.length > 0 && (
        <div className="card">
          <h2>Registered phones for approvals</h2>
          <div className="rows">
            {devices.map((d) => (
              <div key={d.id} className="row">
                <div className="grow"><strong>{d.person}</strong>: {PHONE[d.platform]} ({d.status === "pending" ? "waiting for approval" : "active"})</div>
                <button onClick={() => void removeDevice(d.id)} aria-label={`Remove phone for ${d.person}`}>Remove phone</button>
              </div>
            ))}
          </div>
        </div>
      )}
      {blocks.length > 0 && (
        <div className="card">
          <h2>Blocked Discord accounts</h2>
          <p className="muted">Each was declined three times and can&apos;t ask to link until you allow it.</p>
          <div className="rows">
            {blocks.map((b) => (
              <div key={b.discord_id} className="row">
                <div className="grow">{b.discord_name || b.discord_id} <span className="muted">declined {b.rejections} times</span></div>
                <span className="chip warn-chip">Blocked</span>
                <button onClick={() => void allow(b)} aria-label={`Allow ${b.discord_name || b.discord_id} to ask again`}>Allow</button>
              </div>
            ))}
          </div>
        </div>
      )}
      {removed.length > 0 && (
        <div className="card">
          <h2>Removed</h2>
          <div className="rows">
            {removed.map((p) => (
              <div key={p.id} className="row">
                <div className="grow">{p.display_name} <span className="muted">deleted on {new Date(p.deletes_at).toLocaleDateString("en-IE", { day: "numeric", month: "short" })}</span></div>
                <button onClick={() => void undo(p)} aria-label={`Undo removing ${p.display_name}`}>Undo</button>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="list-grid">
        <div className="card">
          <h2>Removing someone</h2>
          <p className="muted">Their data is deleted 7 days after you remove them. You can undo until then.</p>
        </div>
        <div className="card">
          <h2>Discord links</h2>
          <p className="muted">Each link is approved by the person themselves, on their own device.</p>
        </div>
      </div>
    </section>
  );
}

"use client";

import { useCallback, useEffect, useState } from "react";

import { isLastMethod, LAST_METHOD } from "@yeti/api-client";
import { api } from "@/api/client";
import { askedAgain } from "@/auth";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Person = components["schemas"]["PersonOut"];
type Removed = components["schemas"]["RemovedPerson"];
type Block = components["schemas"]["DiscordBlock"];
type Invite = components["schemas"]["InviteOut"];
type Link = components["schemas"]["InviteLink"];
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
  const [lastOne, setLastOne] = useState<string | null>(null);
  const [devices, setDevices] = useState<Device[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("flatmate");
  const [grants, setGrants] = useState<(typeof GRANTS)[number][]>([]);
  const [invites, setInvites] = useState<Invite[]>([]);
  const [asking, setAsking] = useState(false);
  const [links, setLinks] = useState<Record<string, Link>>({});

  const load = useCallback(async () => {
    const [people, waiting, blocked, devs, open] = await Promise.all([
      api(me.role).GET("/v1/people"),
      api(me.role).GET("/v1/people/removed"),
      api(me.role).GET("/v1/people/discord-blocks"),
      api(me.role).GET("/v1/devices"),
      api(me.role).GET("/v1/people/invites"),
    ]);
    if (people.data && waiting.data && blocked.data) {
      setRows(people.data);
      setRemoved(waiting.data);
      setBlocks(blocked.data);
      if (devs.data) setDevices(devs.data);
      if (open.data) setInvites(open.data);
    } else setNote("Something went wrong on the server. Please try again.");
  }, [me.role]);

  useEffect(() => {
    if (me.role === "owner") void load();
  }, [load, me.role]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    if (asking) return; // a second click would ask for a second invite
    setAsking(true);
    const { data } = await api(me.role).POST("/v1/people/invites", { body: { display_name: name, role, grants } }).finally(() => setAsking(false));
    setNote(data ? `Approve it in Approvals. Then show ${name}'s link here.` : "Could not ask for that invite.");
    if (data) {
      setName("");
      setGrants([]);
    }
  }

  async function show(i: Invite) {
    const { data } = await api(me.role).POST("/v1/people/invites/{invite_id}/link", { params: { path: { invite_id: i.id } } });
    if (data) setLinks((l) => ({ ...l, [i.id]: data }));
    else setNote("That invite is closed.");
    if (!data) await load();
  }

  async function cancel(i: Invite) {
    const { data } = await api(me.role).DELETE("/v1/people/invites/{invite_id}", { params: { path: { invite_id: i.id } } });
    setNote(data ? "Approve the cancel in Approvals." : "That invite is closed.");
  }

  // nothing changes until it is approved (Q70), so the row keeps what core holds
  async function change(p: Person, body: components["schemas"]["PersonPatch"]) {
    // the version this page shows: core refuses a change made from a stale one, and says so
    const { data, error } = await api(me.role).PATCH("/v1/people/{person_id}", { params: { path: { person_id: p.id } }, body: { ...body, version: p.version } });
    const why = (error as { detail?: unknown } | undefined)?.detail;
    setNote(data ? `Approve the change for ${p.display_name} in Approvals.` : typeof why === "string" ? why : "Could not ask for that change.");
    await load();
  }

  function toggle(p: Person, grant: (typeof GRANTS)[number]) {
    const grants = p.grants.includes(grant) ? p.grants.filter((g) => g !== grant) : [...p.grants, grant];
    void change(p, { grants: GRANTS.filter((g) => grants.includes(g)) });
  }

  async function remove(p: Person) {
    if (!window.confirm(`Remove ${p.display_name}? Their data is deleted in 7 days. You can undo until then.`)) return;
    const { data } = await api(me.role).DELETE("/v1/people/{person_id}", { params: { path: { person_id: p.id } } });
    setNote(data ? `Approve removing ${p.display_name} in Approvals.` : "Could not ask to remove them.");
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
    const { data } = await api(me.role).POST("/v1/people/{person_id}/restore", { params: { path: { person_id: p.id } } });
    setNote(data ? `Approve undoing ${p.display_name}'s removal in Approvals.` : "I couldn't ask to undo that.");
    await load();
  }

  async function removeDevice(id: string) {
    // your own last way to approve takes a second press
    if (lastOne !== id && devices.some((d) => d.id === id && d.yours)) {
      const keys = await api(me.role).GET("/v1/passkeys");
      if (isLastMethod(id, devices, keys.data?.items ?? [])) return setLastOne(id);
    }
    setLastOne(null);
    const { response } = await api(me.role).DELETE("/v1/devices/{device_id}", { params: { path: { device_id: id } } });
    if (askedAgain(response, "people", setNote)) return;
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
      <form className="card stack" aria-label="Add someone" onSubmit={(e) => void add(e)}>
        <h2>Add someone</h2>
        <div className="acts">
          <input aria-label="Name" placeholder="Name" value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} />
          <select aria-label="Role" value={role} onChange={(e) => setRole(e.target.value === "partner" || e.target.value === "guest" ? e.target.value : "flatmate")}>
            <option value="partner">Partner</option>
            <option value="flatmate">Flatmate</option>
            <option value="guest">Guest</option>
          </select>
        </div>
        <div className="grants">
          <span className="caption">Can approve</span>
          {GRANTS.map((g) => (
            <label key={g}>
              <input type="checkbox" checked={grants.includes(g)} onChange={() => setGrants((all) => (all.includes(g) ? all.filter((x) => x !== g) : [...all, g]))} /> {GRANT[g]}
            </label>
          ))}
        </div>
        <div className="acts">
          <button type="submit" className="primary" disabled={asking}>Create invite</button>
        </div>
        <p className="muted">One use, 24 hours. You approve it on this device first.</p>
      </form>
      {invites.length > 0 && (
        <section className="card" aria-label="Invited">
          <h2>Invited</h2>
          <div className="rows">
            {invites.map((i) => (
              <div key={i.id} className="stack">
                <div className="row">
                  <div className="grow">{i.display_name} <span className="chip">{word(i.role)}</span> <span className="muted">ends in {Math.max(0, Math.floor((Date.parse(i.expires_at) - Date.now()) / 3600_000))} h</span></div>
                  <button onClick={() => void show(i)} aria-label={`Show ${i.display_name}'s link`}>Show link</button>
                  <button className="danger" onClick={() => void cancel(i)} aria-label={`Cancel ${i.display_name}'s invite`}>Cancel</button>
                </div>
                {links[i.id] && (
                  <div className="stack">
                    <img className="qr" src={links[i.id].qr} alt={`QR code for ${i.display_name}'s invite`} />
                    <code className="link">{links[i.id].url}</code>
                    <div className="acts">
                      <button onClick={() => void navigator.clipboard.writeText(links[i.id].url).then(() => setNote("Link copied."), () => setNote("Copy it by hand."))}>Copy link</button>
                    </div>
                    <p className="muted">Works once. Showing it again makes a new link and the old one stops.</p>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}
      <div className="card table-card">
        <table>
          <thead>
            <tr><th>Person</th><th>Role</th><th>Devices</th><th>Discord</th><th>Can approve</th><th /></tr>
          </thead>
          <tbody>
            {(rows ?? []).map((p) => (
              <tr key={p.id}>
                <td><span className="person"><span className="avatar" aria-hidden="true">{p.display_name.slice(0, 1)}</span>{p.display_name}</span></td>
                <td>
                  {p.role === "owner" ? <span className="chip">{word(p.role)}</span> : (
                    <select aria-label={`${p.display_name}'s role`} value={p.role} onChange={(e) => void change(p, { role: e.target.value as "partner" | "flatmate" | "guest" })}>
                      <option value="partner">Partner</option>
                      <option value="flatmate">Flatmate</option>
                      <option value="guest">Guest</option>
                    </select>
                  )}
                </td>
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
                          <input type="checkbox" checked={p.grants.includes(g)} onChange={() => toggle(p, g)} /> {GRANT[g]}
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
                <button onClick={() => void removeDevice(d.id)} aria-label={`Remove phone for ${d.person}`}>{lastOne === d.id ? "Remove anyway" : "Remove phone"}</button>
              </div>
            ))}
          </div>
          {lastOne && <p role="alert">{LAST_METHOD}</p>}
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

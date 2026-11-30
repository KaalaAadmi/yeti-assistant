"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
import type { Me } from "@/session";

type Person = components["schemas"]["PersonOut"];
type Role = "partner" | "flatmate" | "guest";
const GRANTS = ["shared_calendar", "shared_lists", "shared_notes", "house_routines", "house_devices"] as const;

export function People({ me }: { me: Me }) {
  const [rows, setRows] = useState<Person[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("flatmate");
  // One key per form fill, so a double click or retry adds one person.
  const [key, setKey] = useState(() => crypto.randomUUID());

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/people");
    if (data) setRows(data);
    else setNote("Something went wrong on the server. Please try again.");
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
    if (!window.confirm(`Remove ${p.display_name}?`)) return;
    await api(me.role).DELETE("/v1/people/{person_id}", { params: { path: { person_id: p.id } } });
    await load();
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
          <tr><th>Name</th><th>Role</th><th>Can approve</th><th /></tr>
        </thead>
        <tbody>
          {(rows ?? []).map((p) => (
            <tr key={p.id}>
              <td>{p.display_name}</td>
              <td>{p.role}</td>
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
    </section>
  );
}

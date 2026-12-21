"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Note = components["schemas"]["NoteOut"];

// Your own notes, and the house's. A personal note is read by you and nobody else, the owner included.
export function Notes({ me }: { me: Me }) {
  const [notes, setNotes] = useState<Note[]>([]);
  const [body, setBody] = useState("");
  const [scope, setScope] = useState<"personal" | "shared">("personal");
  const [note, setNote] = useState<string | null>(null);
  const fail = "Something went wrong on the server. Please try again.";

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/notes");
    if (data) setNotes(data);
    else setNote(fail);
  }, [me.role]);
  useEffect(() => void load(), [load]);

  async function add() {
    const { response } = await api(me.role).POST("/v1/notes", { body: { body, scope } });
    setNote(response.ok ? "Saved." : response.status === 403 ? "You need Arnav's permission to write shared notes." : fail);
    if (response.ok) setBody("");
    void load();
  }
  async function remove(id: string) {
    const { response } = await api(me.role).PATCH("/v1/notes/{note_id}", { params: { path: { note_id: id } }, body: { deleted: true } });
    setNote(response.ok ? "Deleted." : fail);
    void load();
  }

  return (
    <section>
      <h2>Notes</h2>
      <p className="muted">Personal notes are only for you. Shared notes are for the whole house.</p>
      {note && <p role="status">{note}</p>}
      <label>
        New note <textarea value={body} onChange={(e) => setBody(e.target.value)} />
      </label>
      <label>
        Who can read it{" "}
        <select value={scope} onChange={(e) => setScope(e.target.value as "personal" | "shared")}>
          <option value="personal">Just me</option>
          <option value="shared">The house</option>
        </select>
      </label>
      <button onClick={() => void add()} disabled={!body.trim()}>Add note</button>
      {notes.length === 0 && <p className="muted">No notes yet.</p>}
      <ul>
        {notes.map((n) => (
          <li key={n.id}>
            <span className="muted">[{n.scope === "shared" ? "house" : "just you"}]</span> {n.title ?? n.body}
            {n.mine && <button onClick={() => void remove(n.id)} aria-label={`Delete note ${n.title ?? n.body}`}>Delete</button>}
          </li>
        ))}
      </ul>
    </section>
  );
}

"use client";

import { Check, Lock, Plus, Search, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Note = components["schemas"]["NoteOut"];

// Your own notes, and the house's. A personal note is read by you and nobody else, the owner included.
export function Notes({ me }: { me: Me }) {
  const [notes, setNotes] = useState<Note[]>([]);
  const [body, setBody] = useState("");
  const [title, setTitle] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const [scope, setScope] = useState<"personal" | "shared">("personal");
  const [note, setNote] = useState<string | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [find, setFind] = useState("");
  const fail = "Something went wrong on the server. Please try again.";

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/notes");
    if (data) setNotes(data);
    else setNote(fail);
  }, [me.role]);
  useEffect(() => void load(), [load]);

  const write = (id: string | null) => {
    const note = notes.find((n) => n.id === id);
    setEditing(id);
    setTitle(note?.title ?? "");
    setBody(note?.body ?? "");
    setScope(note?.scope ?? "personal");
  };
  async function save() {
    const given = { title: title.trim(), body, scope };
    const { response } = editing
      ? await api(me.role).PATCH("/v1/notes/{note_id}", { params: { path: { note_id: editing } }, body: { ...given, deleted: false } })
      : await api(me.role).POST("/v1/notes", { body: { ...given, title: given.title || undefined } });
    setNote(response.ok ? "Saved." : response.status === 403 ? "You need Arnav's permission to write shared notes." : fail);
    if (response.ok) write(null);
    void load();
  }
  async function remove(id: string) {
    const { response } = await api(me.role).PATCH("/v1/notes/{note_id}", { params: { path: { note_id: id } }, body: { deleted: true } });
    setNote(response.ok ? "Deleted." : fail);
    if (response.ok && id === editing) write(null);
    void load();
  }

  const shown = notes.filter((n) => `${n.title ?? ""} ${n.body}`.toLowerCase().includes(find.trim().toLowerCase()));
  const open = notes.find((n) => n.id === picked) ?? null;
  const updated = (n: Note) => new Date(n.updated_at).toLocaleDateString("en-IE", { day: "numeric", month: "short" });
  const group = (title: string, scoped: Note[]) =>
    scoped.length > 0 && (
      <>
        <h3 className="caption">{title}</h3>
        {scoped.map((n) => (
          <div key={n.id} className={`note-row${n.id === picked ? " on" : ""}`}>
            <button className="pick" onClick={() => { setPicked(n.id); if (editing) write(null); }} aria-current={n.id === picked}>
              <strong>{n.title ?? n.body}</strong>
              <span className="muted">{n.scope === "personal" ? "Just you" : "Shared"} · Updated {updated(n)}</span>
            </button>
            {n.can_delete && <button className="icon" onClick={() => void remove(n.id)} aria-label={`Delete note ${n.title ?? n.body}`}><Trash2 size={16} /></button>}
          </div>
        ))}
      </>
    );
  return (
    <section className="notes">
      <div className="notes-list">
        <div className="page-head">
          <h1>Notes</h1>
          <button onClick={() => { setPicked(null); if (editing) write(null); }}><Plus size={16} /> New</button>
        </div>
        <label className="search"><Search size={16} /><input aria-label="Search notes" placeholder="Search notes" value={find} onChange={(e) => setFind(e.target.value)} /></label>
        {notes.length === 0 && <p className="muted">No notes yet.</p>}
        {group("Personal", shown.filter((n) => n.scope === "personal"))}
        {group("Shared house", shown.filter((n) => n.scope === "shared"))}
      </div>
      <div className="notes-detail">
        {note && <p role="status" className="notice">{note}</p>}
        {open && editing !== open.id ? (
          <>
            <div className="acts">
              <span className="chip">{open.scope === "personal" ? <><Lock size={14} /> Personal</> : "Shared with the house"}</span>
              <span className="chip"><Check size={14} /> Updated {updated(open)}</span>
              {open.mine && <button onClick={() => write(open.id)}>Edit</button>}
            </div>
            <h2 className="note-title">{open.title ?? open.body.split("\n")[0]}</h2>
            <p className="note-body">{open.title ? open.body : open.body.split("\n").slice(1).join("\n")}</p>
          </>
        ) : (
          <div className="note-editor">
            <label className="who">
              <Lock size={14} aria-hidden="true" /> Who can read it
              <select value={scope} onChange={(e) => setScope(e.target.value === "shared" ? "shared" : "personal")}>
                <option value="personal">Just me</option>
                <option value="shared">The house</option>
              </select>
            </label>
            <input aria-label="Title" placeholder="Title (optional)" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
            <textarea aria-label="New note" placeholder="Write a note" value={body} onChange={(e) => setBody(e.target.value)} />
            <p className="muted">Personal notes are only for you. Shared notes are for the whole house.</p>
            <div className="acts"><button className="primary" onClick={() => void save()} disabled={!body.trim()}>{editing ? "Save note" : "Add note"}</button></div>
          </div>
        )}
      </div>
    </section>
  );
}

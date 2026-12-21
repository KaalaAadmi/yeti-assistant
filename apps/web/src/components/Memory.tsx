"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Fact = components["schemas"]["MemoryOut"];

// What YETI remembers about you. You can correct a fact or have it forgotten for good.
export function Memory({ me }: { me: Me }) {
  const [facts, setFacts] = useState<Fact[]>([]);
  const [editing, setEditing] = useState<{ id: string; text: string } | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const fail = "Something went wrong on the server. Please try again.";

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/memories");
    if (data) setFacts(data);
    else setNote(fail);
  }, [me.role]);
  useEffect(() => void load(), [load]);

  async function save() {
    if (!editing) return;
    const { response } = await api(me.role).PATCH("/v1/memories/{memory_id}", { params: { path: { memory_id: editing.id } }, body: { text: editing.text } });
    setNote(response.ok ? "Saved." : fail);
    setEditing(null);
    void load();
  }
  async function forget(id: string) {
    const { response } = await api(me.role).DELETE("/v1/memories/{memory_id}", { params: { path: { memory_id: id } } });
    setNote(response.ok ? "Forgotten." : fail);
    void load();
  }

  return (
    <section>
      <h2>Memory</h2>
      <p className="muted">What YETI remembers about you. Nobody else sees this list.</p>
      {note && <p role="status">{note}</p>}
      {facts.length === 0 && <p className="muted">Nothing yet.</p>}
      <ul>
        {facts.map((f) => (
          <li key={f.id}>
            {editing?.id === f.id ? (
              <>
                <input aria-label="Memory text" value={editing.text} onChange={(e) => setEditing({ id: f.id, text: e.target.value })} />
                <button onClick={() => void save()}>Save</button>
              </>
            ) : (
              <>
                {f.text} <button onClick={() => setEditing({ id: f.id, text: f.text })} aria-label={`Edit ${f.text}`}>Edit</button>
                <button onClick={() => void forget(f.id)} aria-label={`Forget ${f.text}`}>Forget</button>
              </>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

"use client";

import { Lock, Plus, Trash2, Users } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type List = components["schemas"]["ListOut"];

// Add and tick only. Deleting a list or an item is by chat, where it can ask the right person.
export function Lists({ me }: { me: Me }) {
  const [lists, setLists] = useState<List[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [text, setText] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/lists");
    if (data) setLists(data);
    else setNote("Something went wrong on the server. Please try again.");
  }, [me.role]);
  useEffect(() => void load(), [load]);

  async function add(e: React.FormEvent, l: List) {
    e.preventDefault();
    const { response } = await api(me.role).POST("/v1/lists/{list_id}/items", { params: { path: { list_id: l.id } }, body: { text: text[l.id] ?? "" } });
    setNote(response.ok ? null : "I couldn't add that.");
    setText({ ...text, [l.id]: "" });
    await load();
  }
  async function tick(item: List["items"][number]) {
    await api(me.role).PATCH("/v1/lists/items/{item_id}", { params: { path: { item_id: item.id } }, body: { done: !item.done } });
    await load();
  }
  async function remove(item: List["items"][number]) {
    const res = await api(me.role).DELETE("/v1/lists/items/{item_id}", {
      params: { path: { item_id: item.id } },
    });
    if (!res.response.ok) {
      setNote("I couldn't delete that item.");
    } else if (res.data?.waiting_approval === true) {
      setNote("Asked for approval to remove that item from the shared list.");
    } else {
      setNote(null);
    }
    await load();
  }

  return (
    <section>
      <div className="page-head"><h1>Lists</h1></div>
      {note && <p role="status" className="notice">{note}</p>}
      <div className="list-grid">
        {(lists ?? []).map((l) => (
          <div key={l.id} className="card">
            <h2>
              <span>{l.name}</span>
              <span className="chip">{l.shared ? <><Users size={14} /> Shared with the house</> : <><Lock size={14} /> Only you</>}</span>
            </h2>
            {l.place && <p className="muted">Reminds you at {l.place}</p>}
            <form className="add-row" onSubmit={(e) => void add(e, l)}>
              <Plus size={16} />
              <input aria-label={`Add to ${l.name}`} placeholder="Add an item" value={text[l.id] ?? ""} onChange={(e) => setText({ ...text, [l.id]: e.target.value })} required />
              <button type="submit">Add</button>
            </form>
            <ul className="items">
              {[...l.items].sort((a, b) => Number(a.done) - Number(b.done)).map((i) => (
                <li key={i.id} className={i.done ? "done" : ""}>
                  <label>
                    <input type="checkbox" checked={i.done} onChange={() => void tick(i)} /> <span>{i.text}</span>
                  </label>
                  <button type="button" className="icon" onClick={() => void remove(i)} aria-label={`Delete ${i.text}`}><Trash2 size={16} /></button>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </section>
  );
}

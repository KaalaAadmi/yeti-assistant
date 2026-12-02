"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@/api/schema";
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

  return (
    <section>
      <h1>Lists</h1>
      {note && <p role="status">{note}</p>}
      {(lists ?? []).map((l) => (
        <div key={l.id}>
          <h2>{l.name} <span className="muted">{l.shared ? "shared with the house" : "only you"}</span></h2>
          <ul>
            {l.items.map((i) => (
              <li key={i.id}>
                <label>
                  <input type="checkbox" checked={i.done} onChange={() => void tick(i)} /> {i.text}
                </label>
              </li>
            ))}
          </ul>
          <form onSubmit={(e) => void add(e, l)}>
            <input aria-label={`Add to ${l.name}`} value={text[l.id] ?? ""} onChange={(e) => setText({ ...text, [l.id]: e.target.value })} required />
            <button type="submit">Add</button>
          </form>
        </div>
      ))}
    </section>
  );
}

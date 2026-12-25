"use client";

import { Lock } from "lucide-react";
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
  const [tab, setTab] = useState<"all" | "personal" | "private">("all");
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

  const kind = (f: Fact) => (f.data_class === "private" ? "private" : "personal");
  const count = (k: "personal" | "private") => facts.filter((f) => kind(f) === k).length;
  const shown = facts.filter((f) => tab === "all" || kind(f) === tab);
  const from = (f: Fact) =>
    [f.source ? `From “${f.source}”` : null, f.source_at ? new Date(f.source_at).toLocaleDateString("en-IE", { day: "numeric", month: "short" }) : null].filter(Boolean).join(" · ");
  return (
    <section>
      <div className="page-head">
        <div>
          <h1>Memory</h1>
          <p className="muted">What YETI remembers about you. Nobody else sees this list.</p>
        </div>
      </div>
      <div className="tabs" role="tablist" aria-label="Memory kind">
        {([["all", `All · ${facts.length}`], ["personal", `Personal · ${count("personal")}`], ["private", `Private · ${count("private")}`]] as const).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{label}</button>
        ))}
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      {shown.length === 0 && <p className="muted">Nothing yet.</p>}
      <div className="rows">
        {shown.map((f) => (
          <div key={f.id} className={`row fact${kind(f) === "private" ? " private" : ""}`}>
            {editing?.id === f.id ? (
              <>
                <input className="grow" aria-label="Memory text" value={editing.text} onChange={(e) => setEditing({ id: f.id, text: e.target.value })} />
                <button onClick={() => void save()}>Save</button>
              </>
            ) : (
              <>
                <div className="grow">
                  <p>{f.text}</p>
                  {from(f) && <p className="muted">{from(f)}</p>}
                </div>
                <span className="chip">{kind(f) === "private" ? <><Lock size={14} /> Private</> : "Personal"}</span>
                <button className="icon" onClick={() => setEditing({ id: f.id, text: f.text })} aria-label={`Edit ${f.text}`}>Edit</button>
                <button className="icon forget" onClick={() => void forget(f.id)} aria-label={`Forget ${f.text}`}>Forget</button>
              </>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

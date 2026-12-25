"use client";

import { Plug } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";
import type { components } from "@yeti/api-client";

type Row = components["schemas"]["ConnectorState"];
// The chip shows core's own state string; only its colour depends on it.
const tone = (state: string) => (state.startsWith("live") ? " ok" : state.startsWith("off") ? " warn-chip" : "");

export function Connectors({ me }: { me: Me }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    const { data, response } = await api(me.role).GET("/v1/health/connectors");
    if (data) setRows(data);
    else setNote(response.status === 403 ? "Only the owner can see this page." : "Something went wrong on the server. Please try again.");
  }, [me.role]);

  useEffect(() => {
    void load();
  }, [load]);

  async function reload() {
    const { data } = await api(me.role).POST("/v1/admin/credentials/reload");
    setNote(data ? `Credentials reloaded from the ${data.source}: ${data.items.length} items.` : "Reload failed. Please try again.");
    await load();
  }

  if (me.role !== "owner") return <p role="alert">Only the owner can see this page.</p>;
  return (
    <section className="wide">
      <div className="page-head">
        <div>
          <h1>Connectors</h1>
          <p className="muted">Outside services YETI may read or act through.</p>
        </div>
        <button onClick={() => void reload()}>Reload credentials</button>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      <div className="connectors">
        {(rows ?? []).map((r) => (
          <article key={r.name} className="card">
            <h2><Plug size={18} aria-hidden="true" /><span>{r.name}</span><span className={`chip${tone(r.state)}`}>{r.state}</span></h2>
            <p className="muted">{r.host ?? "No host"}</p>
          </article>
        ))}
      </div>
    </section>
  );
}

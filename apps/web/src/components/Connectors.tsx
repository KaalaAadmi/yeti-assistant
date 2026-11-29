"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";

type Row = { name: string; state: string; host: string | null };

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
    <section>
      <h1>Connectors</h1>
      <button onClick={() => void reload()}>Reload credentials</button>
      {note && <p role="status">{note}</p>}
      <table>
        <thead>
          <tr><th>Connector</th><th>State</th><th>Host</th></tr>
        </thead>
        <tbody>
          {(rows ?? []).map((r) => (
            <tr key={r.name}><td>{r.name}</td><td>{r.state}</td><td>{r.host ?? "–"}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

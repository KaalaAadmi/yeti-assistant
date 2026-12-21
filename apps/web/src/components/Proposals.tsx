"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Proposal = components["schemas"]["ProposalOut"];

// Changes YETI suggests to your notes. Nothing is written until you approve here.
export function Proposals({ me }: { me: Me }) {
  const [rows, setRows] = useState<Proposal[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const fail = "Something went wrong on the server. Please try again.";

  const load = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/proposals");
    if (data) setRows(data);
    else setNote(fail);
  }, [me.role]);
  useEffect(() => void load(), [load]);

  async function decide(id: string, decision: "approve" | "reject") {
    const { response } = await api(me.role).POST("/v1/proposals/{proposal_id}/decision", { params: { path: { proposal_id: id } }, body: { decision } });
    setNote(response.ok ? (decision === "approve" ? "Applied." : "Rejected.") : response.status === 409 ? "That note changed since it was proposed. Nothing was written." : fail);
    void load();
  }

  const open = rows.filter((r) => r.status === "open");
  return (
    <section>
      <h2>Proposals</h2>
      {note && <p role="status">{note}</p>}
      {open.length === 0 && <p className="muted">Nothing is waiting.</p>}
      {open.map((r) => (
        <article key={r.id}>
          <h3>{r.target_path}</h3>
          <p>{r.reason}</p>
          <pre>{r.diff}</pre>
          <button onClick={() => void decide(r.id, "approve")}>Approve {r.target_path}</button>
          <button onClick={() => void decide(r.id, "reject")}>Reject {r.target_path}</button>
        </article>
      ))}
    </section>
  );
}

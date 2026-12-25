"use client";

import { Check, FilePen } from "lucide-react";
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
      <div className="page-head">
        <div>
          <h1>Proposals</h1>
          <p className="muted">Changes YETI suggests to your notes. Nothing is written until you approve.</p>
        </div>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      {open.length === 0 && <p className="muted">Nothing is waiting.</p>}
      {open.map((r) => (
        <article key={r.id} className="card">
          <h2><FilePen size={20} aria-hidden="true" /><span>{r.target_path}</span></h2>
          <p>{r.reason}</p>
          <pre className="diff">
            {r.diff.split("\n").map((line, i) => (
              <span key={i} className={line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : undefined}>{line + "\n"}</span>
            ))}
          </pre>
          <div className="acts">
            <button className="danger" onClick={() => void decide(r.id, "reject")} aria-label={`Reject ${r.target_path}`}>Reject</button>
            <button className="primary" onClick={() => void decide(r.id, "approve")} aria-label={`Approve ${r.target_path}`}><Check size={16} aria-hidden="true" />Approve</button>
          </div>
        </article>
      ))}
    </section>
  );
}

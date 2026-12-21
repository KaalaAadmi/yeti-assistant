"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Entry = components["schemas"]["HistoryEntry"];

export function History({ me }: { me: Me }) {
  const [rows, setRows] = useState<Entry[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    void api(me.role).GET("/v1/history").then(({ data }) => (data ? setRows(data) : setFailed(true)));
  }, [me.role]);

  if (failed) return <p role="alert">Something went wrong on the server. Please try again.</p>;
  return (
    <section>
      <h1>History</h1>
      <p className="muted">{me.role === "owner" ? "Everyone's requests." : "Your requests."}</p>
      {rows?.length === 0 && <p className="muted">Nothing yet.</p>}
      {(rows ?? []).map((e) => (
        <article key={e.id}>
          <div>
            <span className="muted">{new Date(e.created_at).toLocaleString()}</span>
            {e.user_name && <> {e.user_name}</>} <span className="muted">via {e.channel}, {e.status}</span>
          </div>
          <div>{e.input_text}</div>
          {e.reply_text && <div className="muted">{e.reply_text}</div>}
          {e.tool_calls.map((t, i) => (
            <div key={i} className="muted">
              {t.server}.{t.tool} ({t.risk}): {t.result}
              {t.approval_status && `, approval ${t.approval_status}`}
            </div>
          ))}
        </article>
      ))}
    </section>
  );
}

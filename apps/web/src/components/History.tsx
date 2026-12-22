"use client";

import { Lock } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";

type Entry = components["schemas"]["HistoryEntry"];

const STATUS: Record<string, [string, string]> = { ok: ["Done", "done"], refused: ["Refused", "failed"], awaiting_approval: ["Waiting", "waiting"], error: ["Failed", "failed"] };
const CHANNEL: Record<string, string> = { voice: "Voice", ios: "Phone", android: "Phone", web: "Web", desktop: "Desktop", discord: "Discord", openwebui: "Open WebUI", routine: "Schedule" };
const FILTERS = {
  All: () => true,
  Actions: (e: Entry) => e.tool_calls.length > 0,
  Approvals: (e: Entry) => e.status === "awaiting_approval" || e.tool_calls.some((t) => t.approval_status),
  Failures: (e: Entry) => e.status === "error" || e.status === "refused",
};
const FILTER_NAMES = ["All", "Actions", "Approvals", "Failures"] as const;

/** The time alone for today, else with the date. */
function when(iso: string) {
  const d = new Date(iso);
  const time = d.toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" });
  return d.toDateString() === new Date().toDateString() ? time : `${d.toLocaleDateString("en-IE", { day: "numeric", month: "short" })} ${time}`;
}

export function History({ me }: { me: Me }) {
  const [rows, setRows] = useState<Entry[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [filter, setFilter] = useState<(typeof FILTER_NAMES)[number]>("All");

  useEffect(() => {
    void api(me.role).GET("/v1/history").then(({ data }) => (data ? setRows(data) : setFailed(true)));
  }, [me.role]);

  if (failed) return <p role="alert">Something went wrong on the server. Please try again.</p>;
  const shown = (rows ?? []).filter(FILTERS[filter]);
  return (
    <section className="wide">
      <div className="page-head">
        <div>
          <h1>History</h1>
          <p className="muted">{me.role === "owner" ? "Everyone's requests, and through which surface." : "Your requests, and through which surface."}</p>
        </div>
        <div className="tabs" role="tablist">
          {FILTER_NAMES.map((f) => (
            <button key={f} role="tab" aria-selected={filter === f} onClick={() => setFilter(f)}>{f}</button>
          ))}
        </div>
      </div>
      {rows && shown.length === 0 && <p className="muted">Nothing yet.</p>}
      {shown.length > 0 && (
        <div className="card history">
          {shown.map((e) => {
            const [label, tone] = STATUS[e.status] ?? [e.status, "idle"];
            return (
              <details key={e.id}>
                <summary>
                  <span className="muted when">{when(e.created_at)}</span>
                  <span className={`dot ${tone}`} aria-hidden="true" />
                  <span className="grow">
                    {e.masked ? <span className="chip private"><Lock size={12} aria-hidden="true" /> {e.input_text}</span> : e.input_text}
                  </span>
                  <span className="muted">{e.user_name}</span>
                  <span className="chip">{CHANNEL[e.channel] ?? e.channel}</span>
                  <span className={`state ${tone}`}>{label}</span>
                </summary>
                {e.reply_text && !e.masked && <p className="muted">{e.reply_text}</p>}
                {e.tool_calls.map((t, i) => (
                  <p key={i} className="muted">
                    {t.server}.{t.tool} ({t.risk}): {t.result}
                    {t.approval_status && `, approval ${t.approval_status}`}
                  </p>
                ))}
              </details>
            );
          })}
        </div>
      )}
    </section>
  );
}

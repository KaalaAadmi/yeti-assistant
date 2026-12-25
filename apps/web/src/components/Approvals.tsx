"use client";

import { clockTime } from "@yeti/api-client";
import { Check, Link2, Plus, ScanFace, ShieldCheck, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import { askedAgain, staleSignIn } from "@/auth";
import { createPasskey, passkeysSupported, signWithPasskey } from "@/passkey";
import { SIGNED_BY_WEB, detailsOf, deviceOf, verbOf } from "@yeti/api-client";
import type { Me } from "@/session";
import type { components } from "@yeti/api-client";

type LinkRequest = components["schemas"]["LinkRequestOut"];
type Approval = { id: string; category: string; summary: string; status: string; area?: string | null; outcome?: string | null; result?: string | null; expires_at: string; action?: { server?: string; tool?: string; input?: Record<string, unknown> } | null };

const CATEGORY: Record<string, string> = { own: "Yours", arnav: "Arnav only", shared_house: "Shared house", homelab: "Homelab", people: "People" };

export function Approvals({ me }: { me: Me }) {
  const [rows, setRows] = useState<Approval[] | null>(null);
  const [links, setLinks] = useState<LinkRequest[]>([]);
  const [keys, setKeys] = useState<number | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [tab, setTab] = useState<"waiting" | "decided">("waiting");

  // A request can run out while the page is open. Core refuses a late decision; this stops offering one.
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const tick = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(tick);
  }, []);
  const late = (iso: string) => Date.parse(iso) <= now;

  const load = useCallback(async () => {
    const a = await api(me.role).GET("/v1/approvals");
    if (a.data) setRows(a.data);
    else setNote("Something went wrong on the server. Please try again.");
    const l = await api(me.role).GET("/v1/discord/link-requests");
    if (l.data) setLinks(l.data);
    const k = await api(me.role).GET("/v1/passkeys");
    if (k.data) setKeys(k.data.count);
  }, [me.role]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(
    // a new request for you, or one decided: the list changes without a reload. `ready` covers a reconnect.
    () => watchEvents(me.role, (e) => (e.type === "ready" || e.type === "link.requested" || e.type.startsWith("approval.")) && void load()),
    [me.role, load],
  );

  async function register() {
    if (staleSignIn("approvals", setNote)) return;
    try {
      const opts = await api(me.role).POST("/v1/passkeys/options");
      if (!opts.data) throw new Error();
      const credential = await createPasskey(opts.data);
      const done = await api(me.role).POST("/v1/passkeys", { body: { credential } });
      if (askedAgain(done.response, "approvals", setNote)) return;
      const why = (done.error as { detail?: unknown } | undefined)?.detail; // e.g. sign in again
      setNote(
        !done.data ? (typeof why === "string" ? why : "That didn't work. Please try again.")
        : done.data.pending ? `Approve this browser with a device you already use, then it can approve too. Approve only the card with code ${done.data.code}.`
        : "This browser is registered.",
      );
    } catch {
      setNote("That didn't work. Please try again.");
    }
    await load();
  }

  async function decide(id: string, decision: "approve" | "reject") {
    try {
      const ch = await api(me.role).GET("/v1/approvals/{approval_id}/challenge", {
        params: { path: { approval_id: id }, query: { decision } },
      });
      if (!ch.data) throw new Error();
      const credential = await signWithPasskey(ch.data);
      const res = await api(me.role).POST("/v1/approvals/{approval_id}/decision", {
        params: { path: { approval_id: id } },
        body: { decision, proof: { kind: "passkey", credential } },
      });
      if (!res.data) throw new Error();
      setNote(res.data.approval.result ?? `Marked ${res.data.approval.status}.`);
    } catch {
      setNote("That didn't work. Please try again.");
    }
    await load();
  }

  async function decideLink(id: string, decision: "approve" | "reject") {
    try {
      const ch = await api(me.role).GET("/v1/discord/link-requests/{request_id}/challenge", {
        params: { path: { request_id: id }, query: { decision } },
      });
      if (!ch.data) throw new Error();
      const credential = await signWithPasskey(ch.data);
      const res = await api(me.role).POST("/v1/discord/link-requests/{request_id}/decision", {
        params: { path: { request_id: id } },
        body: { decision, proof: { kind: "passkey", credential } },
      });
      if (!res.data) throw new Error();
      setNote(decision === "approve" ? "Linked." : "Declined.");
    } catch {
      setNote("That didn't work. Please try again.");
    }
    await load();
  }

  if (me.role === "guest") return <p role="alert">Guests don't have approvals.</p>;
  const waiting = (rows ?? []).filter((r) => r.status === "pending");
  const decided = (rows ?? []).filter((r) => r.status !== "pending");
  const shown = tab === "waiting" ? waiting : decided;
  const count = waiting.filter((r) => !late(r.expires_at)).length + links.filter((l) => !late(l.expires_at)).length;
  const buttons = (onApprove: () => void, onReject: () => void) => (
    <div className="acts">
      <button className="danger" onClick={onReject}><X size={16} aria-hidden="true" />Reject</button>
      <button className="primary" onClick={onApprove}><ScanFace size={16} aria-hidden="true" />Approve</button>
    </div>
  );
  return (
    <section className="approvals">
      <header className="page-head">
        <div>
          <h1>Approvals</h1>
          <p className="muted">Things waiting for you. Approve signs with this browser&apos;s passkey.</p>
        </div>
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === "waiting"} onClick={() => setTab("waiting")}>Waiting · {count}</button>
          <button role="tab" aria-selected={tab === "decided"} onClick={() => setTab("decided")}>Decided</button>
        </div>
      </header>
      {note && <p role="status" className="notice">{note}</p>}
      <div className="split">
        <div className="cards">
          {tab === "waiting" && rows !== null && waiting.length + links.length === 0 && <p className="muted">Nothing is waiting for you.</p>}
          {tab === "decided" && decided.length === 0 && <p className="muted">Nothing decided yet.</p>}
          {tab === "waiting" &&
            links.map((l) => (
              <article key={l.id} className="card pending">
                <h2><Link2 size={20} aria-hidden="true" /><span>Link Discord account {l.discord_name} to you?</span><span className="chip">Your account</span></h2>
                <p className="muted">{late(l.expires_at) ? "Expired at" : "Runs out"} {clockTime(l.expires_at)}</p>
                <p className="warn">Only approve if this is your own Discord account. Nobody else can see this request.</p>
                {!late(l.expires_at) && buttons(() => void decideLink(l.id, "approve"), () => void decideLink(l.id, "reject"))}
              </article>
            ))}
          {shown.map((r) => (
            <article key={r.id} className={`card${r.status === "pending" ? " pending" : ""}`}>
              <h2><ShieldCheck size={20} aria-hidden="true" /><span>{r.summary}</span><span className="chip">{CATEGORY[r.category] ?? r.category}</span></h2>
              <p className="muted">{r.status !== "pending" ? r.status.charAt(0).toUpperCase() + r.status.slice(1) : `${late(r.expires_at) ? "Expired at" : "Expires"} ${clockTime(r.expires_at)}`}</p>
              {deviceOf(r.action) && <div>Device: {deviceOf(r.action)}</div>}
              {r.action && <div>Action: {verbOf(r.summary, r.action)}</div>}
              {r.status === "pending" && !late(r.expires_at) && (
                <>
                  {buttons(() => void decide(r.id, "approve"), () => void decide(r.id, "reject"))}
                  <div className="muted">{SIGNED_BY_WEB}</div>
                </>
              )}
              {detailsOf(r.action).length > 0 && (
                <details>
                  <summary>Details</summary>
                  {detailsOf(r.action).map((line) => (
                    <pre key={line}>{line}</pre>
                  ))}
                </details>
              )}
              {r.result && <div className="muted">{r.result}</div>}
            </article>
          ))}
        </div>
        <aside className="card browser">
          <span className="caption">This browser</span>
          {keys === 0 ? (
            <>
              <p>You need to register this browser before you can approve.</p>
              <button onClick={() => void register()} disabled={!passkeysSupported()}><Plus size={16} aria-hidden="true" />Register this browser</button>
            </>
          ) : (
            keys !== null && <span className="chip ok"><Check size={14} aria-hidden="true" />Passkey registered</span>
          )}
          <p className="muted">Approving opens the passkey prompt. Discord, chat and voice can never approve.</p>
        </aside>
      </div>
    </section>
  );
}

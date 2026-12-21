"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import { createPasskey, passkeysSupported, signWithPasskey } from "@/passkey";
import { SIGNED_BY_WEB, detailsOf, deviceOf, verbOf } from "@yeti/api-client";
import type { Me } from "@/session";

type LinkRequest = { id: string; discord_name: string; expires_at: string };
type Approval = { id: string; category: string; summary: string; status: string; area?: string | null; outcome?: string | null; result?: string | null; expires_at: string; action?: { server?: string; tool?: string; input?: Record<string, unknown> } | null };

export function Approvals({ me }: { me: Me }) {
  const [rows, setRows] = useState<Approval[] | null>(null);
  const [links, setLinks] = useState<LinkRequest[]>([]);
  const [keys, setKeys] = useState<number | null>(null);
  const [note, setNote] = useState<string | null>(null);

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
    try {
      const opts = await api(me.role).POST("/v1/passkeys/options");
      if (!opts.data) throw new Error();
      const credential = await createPasskey(opts.data);
      const done = await api(me.role).POST("/v1/passkeys", { body: { credential } });
      setNote(done.data ? "This browser is registered." : "That didn't work. Please try again.");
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
  return (
    <section>
      <h1>Approvals</h1>
      {keys === 0 && (
        <p>
          You need to register this browser before you can approve.{" "}
          <button onClick={() => void register()} disabled={!passkeysSupported()}>Register this browser</button>
        </p>
      )}
      {note && <p role="status">{note}</p>}
      {rows?.length === 0 && links.length === 0 && <p className="muted">Nothing is waiting for you.</p>}
      <ul>
        {links.map((l) => (
          <li key={l.id}>
            <strong>Link Discord account {l.discord_name} to you?</strong>{" "}
            <span className="muted">(runs out {new Date(l.expires_at).toLocaleTimeString()})</span>{" "}
            <button onClick={() => void decideLink(l.id, "approve")}>Approve</button>{" "}
            <button onClick={() => void decideLink(l.id, "reject")}>Reject</button>
          </li>
        ))}
      </ul>
      <ul>
        {(rows ?? []).map((r) => (
          <li key={r.id}>
            <strong>{r.summary}</strong> <span className="muted">({r.category}, {r.status})</span>
            {deviceOf(r.action) && <div>Device: {deviceOf(r.action)}</div>}
            {r.action && <div>Action: {verbOf(r.summary, r.action)}</div>}
            {r.status === "pending" && (
              <>
                {" "}
                <button onClick={() => void decide(r.id, "approve")}>Approve</button>{" "}
                <button onClick={() => void decide(r.id, "reject")}>Reject</button>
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
          </li>
        ))}
      </ul>
    </section>
  );
}

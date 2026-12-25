import { api } from "@/api/client";
import { signWithPasskey } from "@/passkey";

import { SETTLED, tookEffect } from "@yeti/api-client";

/** Signs a routine's approval with this browser's passkey. That signature is the approval.
 * Says what happened. `over`: nothing is left to sign. */
export async function approveRoutine(role: string, approvalId: string): Promise<{ over: boolean; note: string }> {
  const waiting = { over: false, note: "Not saved yet. It is waiting in Approvals for 10 minutes: approve it there." };
  try {
    const params = { path: { approval_id: approvalId } };
    const ch = await api(role).GET("/v1/approvals/{approval_id}/challenge", { params: { ...params, query: { decision: "approve" } } });
    if (!ch.data) return waiting;
    const credential = await signWithPasskey(ch.data);
    const res = await api(role).POST("/v1/approvals/{approval_id}/decision", { params, body: { decision: "approve", proof: { kind: "passkey", credential } } });
    if (!res.data) return waiting;
    const { approval } = res.data;
    return { over: true, note: tookEffect(approval, "approve") ? (approval.result ?? "Saved.") : SETTLED };
  } catch {
    return waiting; // no passkey in this browser, or the person dismissed it
  }
}

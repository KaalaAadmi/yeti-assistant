import { api } from "@/api/client";
import { signWithPasskey } from "@/passkey";

/** Signs a routine's approval with this browser's passkey. That signature is the approval.
 * Says what happened; `saved` is false while it still waits. */
export async function approveRoutine(role: string, approvalId: string): Promise<{ saved: boolean; note: string }> {
  const waiting = { saved: false, note: "Not saved yet. It is waiting in Approvals for 10 minutes: approve it there." };
  try {
    const params = { path: { approval_id: approvalId } };
    const ch = await api(role).GET("/v1/approvals/{approval_id}/challenge", { params: { ...params, query: { decision: "approve" } } });
    if (!ch.data) return waiting;
    const credential = await signWithPasskey(ch.data);
    const res = await api(role).POST("/v1/approvals/{approval_id}/decision", { params, body: { decision: "approve", proof: { kind: "passkey", credential } } });
    return res.data ? { saved: true, note: res.data.approval.result ?? "Saved." } : waiting;
  } catch {
    return waiting; // no passkey in this browser, or the person dismissed it
  }
}

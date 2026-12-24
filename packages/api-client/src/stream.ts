// POST /v1/chat answers with server-sent events. OpenAPI cannot describe them, so the shapes live here.
//   event: text   data: {"text": "..."}                        a chunk of the reply
//   event: notice data: {"text": "..."}                        an earlier request that didn't happen
//   event: card   data: RoutineCard                            something to act on, under the reply
//   event: done   data: {"turn_id", "conversation_id", "data_class", "demo", "status", "cut_off"}
//   event: error  data: {"message": "..."}                     a short, plain sentence
// Milestone 3 adds step-status events. Unknown events are ignored so that change breaks nothing.

import type { RoutineDef } from "./routines";
import type { components } from "./schema";

export type Done = {
  turn_id: string;
  conversation_id: string;
  data_class: "public" | "personal" | "private";
  demo: boolean;
  status: "ok" | "refused" | "awaiting_approval" | "error";
  /** The reply stopped at the model's output limit. What streamed is kept; "Continue" asks for the rest. */
  cut_off?: boolean;
  /** The reply as it may be said aloud; only on a turn that was spoken. */
  spoken?: string | null;
};

/** A routine asked for in chat, exactly as the approval holds it. */
export type RoutineCard = {
  kind: "routine";
  approval_id: string;
  routine_id: string;
  /** This person's own device signs it; else it waits for `approver`. */
  mine: boolean;
  approver: string;
  summary: string;
  definition: RoutineDef;
  expires_at: string;
};

/** A set of outfits from the Wardrobe Engine. */
export type OutfitCard = { kind: "outfit" } & components["schemas"]["OutfitSet"];

/** The local first verdict on something to buy. */
export type VerdictCard = { kind: "verdict"; id: number; name: string; verdict: string; reason: string; text: string; demo: boolean };

export type ChatEvent =
  | { type: "notice"; text: string }
  | { type: "card"; card: RoutineCard | OutfitCard | VerdictCard }
  | { type: "text"; text: string }
  | { type: "done"; done: Done }
  | { type: "error"; message: string };

/** Turns a byte stream of server-sent events into chat events. Handles chunks split anywhere. */
export async function* readChatEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (value) buffer += decoder.decode(value, { stream: true });
    let end: number;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const event = parseBlock(buffer.slice(0, end));
      buffer = buffer.slice(end + 2);
      if (event) yield event;
    }
    if (done) return;
  }
}

function parseBlock(block: string): ChatEvent | null {
  let name = "";
  let data = "";
  for (const line of block.split("\n")) {
    if (line.startsWith("event: ")) name = line.slice(7);
    else if (line.startsWith("data: ")) data += line.slice(6);
  }
  if (!name || !data) return null;
  const payload = JSON.parse(data);
  if (name === "text") return { type: "text", text: payload.text };
  if (name === "notice") return { type: "notice", text: payload.text };
  if (name === "card" && (payload.kind === "routine" || payload.kind === "outfit" || payload.kind === "verdict")) return { type: "card", card: payload };
  if (name === "done") return { type: "done", done: payload };
  if (name === "error") return { type: "error", message: payload.message };
  return null;
}

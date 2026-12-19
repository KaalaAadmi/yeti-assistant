// POST /v1/chat answers with server-sent events. OpenAPI cannot describe them, so the shapes live here.
//   event: text   data: {"text": "..."}                        a chunk of the reply
//   event: done   data: {"turn_id", "conversation_id", "data_class", "demo", "status", "cut_off"}
//   event: error  data: {"message": "..."}                     a short, plain sentence
// Milestone 3 adds step-status events. Unknown events are ignored so that change breaks nothing.

export type Done = {
  turn_id: string;
  conversation_id: string;
  data_class: "public" | "personal" | "private";
  demo: boolean;
  status: "ok" | "refused" | "awaiting_approval" | "error";
  /** The reply stopped at the model's output limit. What streamed is kept; "Continue" asks for the rest. */
  cut_off?: boolean;
};

export type ChatEvent =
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
  if (name === "done") return { type: "done", done: payload };
  if (name === "error") return { type: "error", message: payload.message };
  return null;
}

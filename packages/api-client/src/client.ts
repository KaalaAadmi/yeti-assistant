import createClient from "openapi-fetch";

import type { paths } from "./schema";
import { type ChatEvent, readChatEvents } from "./stream";

type Deps = { baseUrl: string; fetchImpl?: typeof fetch };
type Sending = Deps & { surface?: "voice" };

/** Typed client. `devUser` is the role sent as X-Dev-User until real sign-in replaces it. */
export function createApi(devUser: string | undefined, { baseUrl, fetchImpl }: Deps) {
  const headers: Record<string, string> = devUser ? { "X-Dev-User": devUser } : {};
  return createClient<paths>({ baseUrl, headers, ...(fetchImpl ? { fetch: fetchImpl } : {}) });
}

export const UNREACHABLE = "I can't reach YETI right now. Is core running?";

/** Send a message and yield the reply as it streams. Never throws for a failed reply: yields `error`. */
export async function* sendMessage(
  devUser: string,
  message: string,
  conversationId: string | null,
  { baseUrl, fetchImpl = fetch, surface }: Sending,
): AsyncGenerator<ChatEvent> {
  let response: Response;
  try {
    response = await fetchImpl(`${baseUrl}/v1/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dev-User": devUser },
      body: JSON.stringify({ message, conversation_id: conversationId, ...(surface ? { surface } : {}) }),
    });
  } catch {
    yield { type: "error", message: UNREACHABLE };
    return;
  }
  if (!response.ok || !response.body) {
    yield { type: "error", message: plainError(response.status) };
    return;
  }
  yield* readChatEvents(response.body);
}

export function plainError(status: number): string {
  if (status === 401) return "You are signed out. Pick who you are again.";
  if (status === 404) return "That conversation isn't yours or no longer exists.";
  if (status === 501) return "Sign-in isn't set up on this server yet.";
  return "Something went wrong on the server. Please try again.";
}

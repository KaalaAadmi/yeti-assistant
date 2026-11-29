import createClient from "openapi-fetch";

import type { paths } from "./schema";
import { type ChatEvent, readChatEvents } from "./stream";

export const CORE_URL = process.env.NEXT_PUBLIC_YETI_CORE_URL ?? "http://127.0.0.1:8000";

/** The signed-in dev user's role, sent as X-Dev-User. Real sign-in (Authentik) replaces this header. */
export function api(devUser?: string) {
  const headers: Record<string, string> = devUser ? { "X-Dev-User": devUser } : {};
  return createClient<paths>({ baseUrl: CORE_URL, headers });
}

export class ApiError extends Error {}

/** Send a message and yield the reply as it streams. Never throws for a failed reply: yields `error`. */
export async function* sendMessage(
  devUser: string,
  message: string,
  conversationId: string | null,
  fetchImpl: typeof fetch = fetch,
): AsyncGenerator<ChatEvent> {
  let response: Response;
  try {
    response = await fetchImpl(`${CORE_URL}/v1/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dev-User": devUser },
      body: JSON.stringify({ message, conversation_id: conversationId }),
    });
  } catch {
    yield { type: "error", message: "I can't reach YETI right now. Is core running?" };
    return;
  }
  if (!response.ok || !response.body) {
    yield { type: "error", message: await plainError(response) };
    return;
  }
  yield* readChatEvents(response.body);
}

async function plainError(response: Response): Promise<string> {
  if (response.status === 401) return "You are signed out. Pick who you are again.";
  if (response.status === 404) return "That conversation isn't yours or no longer exists.";
  if (response.status === 501) return "Sign-in isn't set up on this server yet.";
  return "Something went wrong on the server. Please try again.";
}

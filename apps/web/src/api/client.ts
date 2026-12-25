import { type ChatEvent, createApi, sendMessage as send } from "@yeti/api-client";

export const CORE_URL = process.env.NEXT_PUBLIC_YETI_CORE_URL ?? "http://127.0.0.1:8000";

/** The typed client from packages/api-client, pointed at this app's core. `devUser` is sent as X-Dev-User. */
export const api = (devUser?: string) => createApi(devUser, { baseUrl: CORE_URL });

export class ApiError extends Error {}

/** Send a message and yield the reply as it streams. Never throws for a failed reply: yields `error`. */
export function sendMessage(
  devUser: string,
  message: string,
  conversationId: string | null,
  fetchImpl?: typeof fetch,
  surface?: "voice",
): AsyncGenerator<ChatEvent> {
  return send(devUser, message, conversationId, { baseUrl: CORE_URL, fetchImpl, surface });
}

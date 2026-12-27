import { type ChatEvent, createApi, sendMessage as send } from "@yeti/api-client";

import { CORE_URL } from "./core";
import { authFetch } from "./session";

export { CORE_URL };

/** The typed client from packages/api-client, pointed at this app's core. `devUser` is sent as X-Dev-User. */
export const api = (devUser?: string) => createApi(devUser, { baseUrl: CORE_URL, fetchImpl: authFetch });

export class ApiError extends Error {}

/** Send a message and yield the reply as it streams. Never throws for a failed reply: yields `error`. */
export function sendMessage(
  devUser: string,
  message: string,
  conversationId: string | null,
  fetchImpl?: typeof fetch,
  surface?: "voice",
): AsyncGenerator<ChatEvent> {
  return send(devUser, message, conversationId, { baseUrl: CORE_URL, fetchImpl: fetchImpl ?? authFetch, surface });
}

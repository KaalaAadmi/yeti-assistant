// Chat state: a streamed reply is built up chunk by chunk, "(demo data)" comes from the done event,
// and a failed send keeps the message so it can be retried.
import { fetch as streamingFetch } from "expo/fetch"; // React Native's own fetch does not stream a body
import { useCallback, useRef, useState } from "react";
import { sendMessage } from "@yeti/api-client";

import { API_URL } from "./config";

export type Message = {
  id: string;
  from: "me" | "yeti";
  text: string;
  demo?: boolean;
  failed?: boolean;
  /** For a failed reply: the user's text to send again. */
  retry?: string;
};

type Send = typeof sendMessage;

export function useChat(role: string, send: Send = sendMessage, fetchImpl: typeof fetch = streamingFetch as unknown as typeof fetch) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const conversation = useRef<string | null>(null);
  const counter = useRef(0);

  const ask = useCallback(
    async (text: string, replace?: string) => {
      const trimmed = text.trim();
      if (!trimmed || busy) return;
      setBusy(true);
      const n = ++counter.current;
      const answer = `a${n}`;
      // A retry replaces its own failed reply and the question before it, so the question shows once.
      // Any other send leaves the history alone.
      setMessages((m) => {
        const failed = replace ? m.findIndex((x) => x.id === replace) : -1;
        const kept = failed < 0 ? m : [...m.slice(0, Math.max(0, failed - 1)), ...m.slice(failed + 1)];
        return [...kept, { id: `q${n}`, from: "me", text: trimmed }, { id: answer, from: "yeti", text: "" }];
      });
      const update = (change: (old: Message) => Partial<Message>) =>
        setMessages((all) => all.map((x) => (x.id === answer ? { ...x, ...change(x) } : x)));
      for await (const event of send(role, trimmed, conversation.current, { baseUrl: API_URL, fetchImpl })) {
        if (event.type === "text") update((old) => ({ text: old.text + event.text }));
        else if (event.type === "error") update(() => ({ text: event.message, failed: true, retry: trimmed }));
        else {
          conversation.current = event.done.conversation_id;
          update(() => ({ demo: event.done.demo }));
        }
      }
      setBusy(false);
    },
    [busy, role, send, fetchImpl],
  );

  return { messages, busy, ask };
}

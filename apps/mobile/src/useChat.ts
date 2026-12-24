// Chat state: a streamed reply is built up chunk by chunk, "(demo data)" comes from the done event,
// and a failed send keeps the message so it can be retried.
// An offline queue keeps messages in memory only, sending them in order when connected.
import { fetch as streamingFetch } from "expo/fetch"; // React Native's own fetch does not stream a body
import { useCallback, useEffect, useRef, useState } from "react";
import { type OutfitCard, type RoutineCard, type Source, type VerdictCard, sendMessage } from "@yeti/api-client";

import { API_URL } from "./config";

export type Message = {
  id: string;
  from: "me" | "yeti";
  text: string;
  demo?: boolean;
  /** Web pages the reply was made from. */
  sources?: Source[];
  failed?: boolean;
  queued?: boolean;
  /** The reply stopped at the model's output limit. The text is kept; "Continue" asks for the rest. */
  cutOff?: boolean;
  cards?: (RoutineCard | OutfitCard | VerdictCard)[];
  /** For a failed reply: the user's text to send again. */
  retry?: string;
  /** The words were spoken: a mic marks them, and sending them again says so too. */
  voice?: boolean;
};

type Send = typeof sendMessage;

type QueuedItem = {
  text: string;
  qId: string;
  replace?: string;
  spoken?: boolean;
};

export function useChat(
  role: string,
  offline = false,
  send: Send = sendMessage,
  fetchImpl: typeof fetch = streamingFetch as unknown as typeof fetch,
) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const conversation = useRef<string | null>(null);
  const counter = useRef(0);
  const queue = useRef<QueuedItem[]>([]);

  const sendActual = useCallback(
    async (text: string, qId: string, replace?: string, spoken?: boolean) => {
      let aloud: string | undefined;
      setBusy(true);
      const n = ++counter.current;
      const answer = `a${n}`;

      setMessages((m) => {
        const failed = replace ? m.findIndex((x) => x.id === replace) : -1;
        const kept = failed < 0 ? m : [...m.slice(0, Math.max(0, failed - 1)), ...m.slice(failed + 1)];
        // If qId already exists (was queued), mark it not queued; otherwise add it
        const exists = kept.some((x) => x.id === qId);
        const updated = exists
          ? kept.map((x) => (x.id === qId ? { ...x, queued: false } : x))
          : [...kept, { id: qId, from: "me" as const, text, voice: spoken }];
        return [...updated, { id: answer, from: "yeti" as const, text: "" }];
      });

      const update = (change: (old: Message) => Partial<Message>) =>
        setMessages((all) => all.map((x) => (x.id === answer ? { ...x, ...change(x) } : x)));

      try {
        for await (const event of send(role, text, conversation.current, { baseUrl: API_URL, fetchImpl, surface: spoken ? "voice" : undefined })) {
          if (event.type === "text") update((old) => ({ text: old.text + event.text }));
          else if (event.type === "notice") // its own bubble, above the reply: it is no part of it
            setMessages((all) => all.flatMap((x) => (x.id === answer ? [{ id: `n${n}`, from: "yeti" as const, text: event.text }, x] : [x])));
          else if (event.type === "card") update((old) => ({ cards: [...(old.cards ?? []), event.card] }));
          else if (event.type === "error") update(() => ({ text: event.message, failed: true, retry: text, voice: spoken }));
          else {
            conversation.current = event.done.conversation_id;
            update(() => ({ demo: event.done.demo, sources: event.done.sources, cutOff: event.done.cut_off === true }));
            // a private reply is never played: only you know who else can hear (Q74)
            aloud = event.done.data_class === "private" ? undefined : (event.done.spoken ?? undefined);
          }
        }
      } catch {
        update(() => ({ text: "I can't reach YETI right now. Is core running?", failed: true, retry: text, voice: spoken }));
      }
      setBusy(false);
      return aloud;
    },
    [role, send, fetchImpl],
  );

  const ask = useCallback(
    /** Returns what to say aloud, if the reply to a spoken message has something. */
    async (text: string, replace?: string, spoken?: boolean) => {
      const trimmed = text.trim();
      if (!trimmed) return;
      const n = ++counter.current;
      const qId = `q${n}`;

      if (offline) {
        // Enqueue in memory only
        queue.current.push({ text: trimmed, qId, replace, spoken });
        setMessages((m) => [...m, { id: qId, from: "me", text: trimmed, queued: true, voice: spoken }]);
        return;
      }

      return sendActual(trimmed, qId, replace, spoken);
    },
    [offline, sendActual],
  );

  // When connection comes back, flush in-memory queue in FIFO order
  useEffect(() => {
    if (!offline && queue.current.length > 0 && !busy) {
      const next = queue.current.shift();
      if (next) {
        void sendActual(next.text, next.qId, next.replace, next.spoken);
      }
    }
  }, [offline, busy, sendActual]);

  return { messages, busy, ask };
}

"use client";

import { useCallback, useEffect, useState } from "react";

import { api, sendMessage } from "@/api/client";
import type { Me } from "@/session";
import { Requests } from "./Requests";

type Message = { id: string; from: "me" | "yeti"; text: string; demo?: boolean; failed?: boolean; cutOff?: boolean };
type Conversation = { id: string; first_message: string | null };

export function Chat({ me }: { me: Me }) {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);

  const refreshList = useCallback(async () => {
    const { data } = await api(me.role).GET("/v1/conversations");
    if (data) setConversations(data);
  }, [me.role]);

  useEffect(() => {
    void refreshList();
  }, [refreshList]);

  async function open(id: string | null) {
    setCurrent(id);
    setMessages([]);
    if (!id) return;
    const { data } = await api(me.role).GET("/v1/conversations/{conversation_id}", {
      params: { path: { conversation_id: id } },
    });
    setMessages(
      (data ?? []).flatMap((t) => [
        { id: `${t.id}-q`, from: "me" as const, text: t.input_text },
        ...(t.reply_text
          ? [{ id: `${t.id}-a`, from: "yeti" as const, text: t.reply_text, demo: t.used_fake_data, failed: t.status === "error" }]
          : []),
      ]),
    );
  }

  async function send(e: React.FormEvent) {
    e.preventDefault();
    await ask(draft);
  }

  async function ask(typed: string) {
    const text = typed.trim();
    if (!text || busy) return;
    setDraft("");
    setBusy(true);
    const stamp = Date.now();
    const answerId = `${stamp}-a`;
    setMessages((m) => [...m, { id: `${stamp}-q`, from: "me", text }, { id: answerId, from: "yeti", text: "" }]);
    const update = (change: Partial<Message> | ((old: Message) => Partial<Message>)) =>
      setMessages((all) =>
        all.map((x) => (x.id === answerId ? { ...x, ...(typeof change === "function" ? change(x) : change) } : x)),
      );
    for await (const event of sendMessage(me.role, text, current)) {
      if (event.type === "text") update((old) => ({ text: old.text + event.text }));
      else if (event.type === "error") update({ text: event.message, failed: true });
      else {
        update({ demo: event.done.demo, cutOff: event.done.cut_off === true });
        if (!current) setCurrent(event.done.conversation_id);
      }
    }
    setBusy(false);
    void refreshList();
  }

  return (
    <div className="chat">
      <aside>
        <button onClick={() => void open(null)}>New conversation</button>
        <ul>
          {conversations.map((c) => (
            <li key={c.id}>
              <button className={c.id === current ? "active" : ""} onClick={() => void open(c.id)}>
                {c.first_message ?? "Conversation"}
              </button>
            </li>
          ))}
        </ul>
      </aside>
      <main>
        <Requests role={me.role} />
        <ol aria-live="polite">
          {messages.map((m, i) => (
            <li key={m.id} className={`${m.from} ${m.failed ? "failed" : ""}`}>
              {m.text || "…"}
              {m.demo && <span className="demo"> (demo data)</span>}
              {m.cutOff && <span className="cut-off"> Cut off</span>}
              {m.cutOff && i === messages.length - 1 && !busy && (
                <button type="button" onClick={() => void ask("Continue")}>
                  Continue
                </button>
              )}
            </li>
          ))}
        </ol>
        <form onSubmit={send}>
          <input
            aria-label="Message"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Ask YETI something"
            disabled={busy}
          />
          <button type="submit" disabled={busy || !draft.trim()}>
            Send
          </button>
        </form>
      </main>
    </div>
  );
}

"use client";

import { Plus, SendHorizontal } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { api, sendMessage } from "@/api/client";
import type { Me } from "@/session";
import type { Draft, OutfitCard, RoutineCard as Card, VerdictCard } from "@yeti/api-client";
import { useCallMe } from "@/useCallMe";
import { Outfit, Verdict } from "./Outfit";
import { Requests } from "./Requests";
import { RoutineCard } from "./RoutineCard";

type Message = { id: string; from: "me" | "yeti"; text: string; demo?: boolean; failed?: boolean; cutOff?: boolean; cards?: (Card | OutfitCard | VerdictCard)[] };
type Conversation = { id: string; first_message: string | null };

const SUGGESTIONS = ["When should I leave today?", "Lights off downstairs", "Add oat milk to the shopping list", "What's on tonight?", "Request a film for Friday"];

export function Chat({ me, onEdit = () => {} }: { me: Me; onEdit?: (d: Draft) => void }) {
  const callMe = useCallMe(me);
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
      else if (event.type === "notice") // its own line, above the reply: it is no part of it
        setMessages((all) => all.flatMap((x) => (x.id === answerId ? [{ id: `${stamp}-n`, from: "yeti" as const, text: event.text }, x] : [x])));
      else if (event.type === "card") update((old) => ({ cards: [...(old.cards ?? []), event.card] }));
      else if (event.type === "error") update({ text: event.message, failed: true });
      else {
        update({ demo: event.done.demo, cutOff: event.done.cut_off === true });
        if (!current) setCurrent(event.done.conversation_id);
      }
    }
    setBusy(false);
    void refreshList();
  }

  const hour = new Date().getHours();
  const hello = hour < 12 ? "Morning" : hour < 18 ? "Afternoon" : "Evening";
  const title = conversations.find((c) => c.id === current)?.first_message;
  const composer = (
    <form className="composer" onSubmit={send}>
      <input aria-label="Message" value={draft} onChange={(e) => setDraft(e.target.value)} placeholder="Ask YETI anything…" disabled={busy} />
      <button type="submit" aria-label="Send" disabled={busy || !draft.trim()} className="primary">
        <SendHorizontal size={18} aria-hidden="true" />
      </button>
    </form>
  );
  return (
    <div className="chat">
      <aside>
        <button onClick={() => void open(null)}><Plus size={16} aria-hidden="true" />New conversation</button>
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
        {title && <header><h1>{title}</h1></header>}
        <Requests role={me.role} />
        {!current && messages.length === 0 ? (
          <div className="empty">
            <h1>{hello}, {callMe}. What can I do?</h1>
            <div className="chips">
              {SUGGESTIONS.map((q, i) => (
                <button key={q} style={{ "--i": i } as React.CSSProperties} onClick={() => void ask(q)}>{q}</button>
              ))}
            </div>
            {composer}
          </div>
        ) : (
          <>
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
                  {m.cards?.map((c, n) =>
                    c.kind === "outfit" ? <Outfit key={n} role={me.role} outfit={c} /> : c.kind === "verdict" ? <Verdict key={n} role={me.role} check={c} /> : <RoutineCard key={c.approval_id} role={me.role} card={c} onEdit={onEdit} />,
                  )}
                </li>
              ))}
            </ol>
            {composer}
          </>
        )}
      </main>
    </div>
  );
}

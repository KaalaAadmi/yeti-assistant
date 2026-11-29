"use client";

import { useEffect, useState } from "react";

import { type Me, getMe, setMe } from "@/session";

import { Chat } from "./Chat";
import { Connectors } from "./Connectors";
import { LoginPicker } from "./LoginPicker";

export function Shell() {
  const [me, setMeState] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [page, setPage] = useState<"chat" | "connectors">("chat");

  useEffect(() => {
    setMeState(getMe());
    setReady(true);
  }, []);

  if (!ready) return null;
  if (!me) return <LoginPicker onPick={setMeState} />;
  return (
    <>
      <header>
        <strong>YETI</strong>
        <nav>
          <button onClick={() => setPage("chat")} aria-current={page === "chat"}>Chat</button>
          {me.role === "owner" && (
            <button onClick={() => setPage("connectors")} aria-current={page === "connectors"}>Connectors</button>
          )}
        </nav>
        <span>
          {me.name} <span className="muted">({me.role})</span>{" "}
          <button onClick={() => { setMe(null); setMeState(null); setPage("chat"); }}>Switch user</button>
        </span>
      </header>
      {page === "chat" ? <Chat me={me} /> : <Connectors me={me} />}
    </>
  );
}

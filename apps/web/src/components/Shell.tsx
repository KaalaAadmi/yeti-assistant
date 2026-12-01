"use client";

import { useEffect, useState } from "react";

import { type Me, getMe, setMe } from "@/session";

import { Approvals } from "./Approvals";
import { Chat } from "./Chat";
import { Connectors } from "./Connectors";
import { History } from "./History";
import { LoginPicker } from "./LoginPicker";
import { People } from "./People";
import { Settings } from "./Settings";

type Page = "chat" | "approvals" | "history" | "people" | "connectors" | "settings";

export function Shell() {
  const [me, setMeState] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [page, setPage] = useState<Page>("chat");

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
          {me.role !== "guest" && (
            <button onClick={() => setPage("approvals")} aria-current={page === "approvals"}>Approvals</button>
          )}
          <button onClick={() => setPage("history")} aria-current={page === "history"}>History</button>
          {me.role !== "guest" && (
            <button onClick={() => setPage("settings")} aria-current={page === "settings"}>Settings</button>
          )}
          {me.role === "owner" && (
            <>
              <button onClick={() => setPage("people")} aria-current={page === "people"}>People</button>
              <button onClick={() => setPage("connectors")} aria-current={page === "connectors"}>Connectors</button>
            </>
          )}
        </nav>
        <span>
          {me.name} <span className="muted">({me.role})</span>{" "}
          <button onClick={() => { setMe(null); setMeState(null); setPage("chat"); }}>Switch user</button>
        </span>
      </header>
      {page === "chat" && <Chat me={me} />}
      {page === "approvals" && <Approvals me={me} />}
      {page === "history" && <History me={me} />}
      {page === "settings" && <Settings me={me} />}
      {page === "people" && <People me={me} />}
      {page === "connectors" && <Connectors me={me} />}
    </>
  );
}

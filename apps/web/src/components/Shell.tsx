"use client";

import { useEffect, useState } from "react";

import { type Me, getMe, setMe } from "@/session";

import { Approvals } from "./Approvals";
import { Chat } from "./Chat";
import { Connectors } from "./Connectors";
import { History } from "./History";
import { Home } from "./Home";
import { Media } from "./Media";
import { LoginPicker } from "./LoginPicker";
import { Memory } from "./Memory";
import { Lists } from "./Lists";
import { Notes } from "./Notes";
import { People } from "./People";
import { Proposals } from "./Proposals";
import { Reminders } from "./Reminders";
import { Settings } from "./Settings";
import { Toasts } from "./Toasts";
import { TodayScreen } from "./Today";

type Page = "chat" | "today" | "home" | "media" | "approvals" | "history" | "people" | "connectors" | "settings" | "notes" | "reminders" | "lists" | "memory" | "proposals";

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
            <button onClick={() => setPage("today")} aria-current={page === "today"}>Today</button>
          )}
          {me.role !== "guest" && (
            <button onClick={() => setPage("home")} aria-current={page === "home"}>Home</button>
          )}
          {me.role !== "guest" && (
            <button onClick={() => setPage("media")} aria-current={page === "media"}>Media</button>
          )}
          {me.role !== "guest" && (
            <button onClick={() => setPage("approvals")} aria-current={page === "approvals"}>Approvals</button>
          )}
          {me.role !== "guest" && (
            <>
              <button onClick={() => setPage("notes")} aria-current={page === "notes"}>Notes</button>
              <button onClick={() => setPage("reminders")} aria-current={page === "reminders"}>Reminders</button>
              <button onClick={() => setPage("lists")} aria-current={page === "lists"}>Lists</button>
              <button onClick={() => setPage("memory")} aria-current={page === "memory"}>Memory</button>
            </>
          )}
          <button onClick={() => setPage("history")} aria-current={page === "history"}>History</button>
          {me.role !== "guest" && (
            <button onClick={() => setPage("settings")} aria-current={page === "settings"}>Settings</button>
          )}
          {me.role === "owner" && (
            <>
              <button onClick={() => setPage("proposals")} aria-current={page === "proposals"}>Proposals</button>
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
      {me.role !== "guest" && <Toasts me={me} />}
      {page === "chat" && <Chat me={me} />}
      {page === "today" && <TodayScreen me={me} />}
      {page === "home" && <Home me={me} />}
      {page === "media" && <Media me={me} />}
      {page === "approvals" && <Approvals me={me} />}
      {page === "history" && <History me={me} />}
      {page === "notes" && <Notes me={me} />}
      {page === "reminders" && <Reminders me={me} />}
      {page === "lists" && <Lists me={me} />}
      {page === "memory" && <Memory me={me} />}
      {page === "proposals" && <Proposals me={me} />}
      {page === "settings" && <Settings me={me} />}
      {page === "people" && <People me={me} />}
      {page === "connectors" && <Connectors me={me} />}
    </>
  );
}

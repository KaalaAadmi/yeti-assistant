"use client";

import type { Draft } from "@yeti/api-client";
import { Activity, Bell, Boxes, ChartColumn, FilePen, Film, History as HistoryIcon, House, Lightbulb, ListChecks, Menu, MessageCircle, Notebook, Plug, ShieldCheck, SlidersHorizontal, Sun, Users, X, Repeat, Shirt } from "lucide-react";
import { Wardrobe } from "./Wardrobe";
import { useEffect, useState, useRef } from "react";

import { api } from "@/api/client";
import { watchEvents } from "@/api/events";
import { onSignedOut, session } from "@/api/session";
import { NO_ACCESS, signedIn, signOut } from "@/auth";
import { hasMethod } from "@yeti/api-client";
import { type Me, getMe } from "@/session";

import { Approvals } from "./Approvals";
import { Shut } from "./Away";
import { Chat } from "./Chat";
import { Connectors } from "./Connectors";
import { History } from "./History";
import { Home } from "./Home";
import { Lights } from "./Lights";
import { Media } from "./Media";
import { SignIn } from "./SignIn";
import { Memory } from "./Memory";
import { Orb } from "./Orb";
import { Lists } from "./Lists";
import { Notes } from "./Notes";
import { Services, System, Usage } from "./House";
import { People } from "./People";
import { Proposals } from "./Proposals";
import { Reminders } from "./Reminders";
import { Settings } from "./Settings";
import { Toasts } from "./Toasts";
import { TodayScreen } from "./Today";

type Page = "chat" | "today" | "home" | "routines" | "media" | "approvals" | "history" | "people" | "connectors" | "settings" | "notes" | "reminders" | "lists" | "memory" | "proposals" | "wardrobe" | "services" | "system" | "usage";
type Item = { page: Page; label: string; icon: typeof Sun };

const MAIN: Item[] = [
  { page: "chat", label: "Chat", icon: MessageCircle },
  { page: "today", label: "Today", icon: Sun },
  { page: "approvals", label: "Approvals", icon: ShieldCheck },
  { page: "home", label: "Home", icon: House },
  { page: "routines", label: "Routines", icon: Repeat },
  { page: "lists", label: "Lists", icon: ListChecks },
  { page: "reminders", label: "Reminders", icon: Bell },
  { page: "notes", label: "Notes", icon: Notebook },
  { page: "memory", label: "Memory", icon: Lightbulb },
  { page: "wardrobe", label: "Wardrobe", icon: Shirt },
  { page: "media", label: "Media", icon: Film },
];
// History shows to every signed-in person (core scopes it to their own requests). The rest of the group is the owner's.
const HOUSE: Item[] = [
  { page: "people", label: "People", icon: Users },
  { page: "connectors", label: "Connectors", icon: Plug },
  { page: "services", label: "Services", icon: Boxes },
  { page: "system", label: "System", icon: Activity },
  { page: "usage", label: "Usage", icon: ChartColumn },
  { page: "history", label: "History", icon: HistoryIcon },
  { page: "proposals", label: "Proposals", icon: FilePen },
];
const OWNER_ONLY: Page[] = ["people", "connectors", "proposals", "wardrobe", "services", "system", "usage"];

/** What waits for this person: pending approvals plus Discord link requests. Refreshes on the live stream. */
function useWaiting(me: Me | null): number {
  const [n, setN] = useState(0);
  const [pulse, setPulse] = useState(0);
  const role = me?.role;
  useEffect(() => {
    if (!role || role === "guest") return;
    return watchEvents(role, (e) => {
      if (e.type === "ready" || e.type === "link.requested" || e.type.startsWith("approval.")) setPulse((p) => p + 1);
    });
  }, [role]);
  useEffect(() => {
    if (!role || role === "guest") return setN(0);
    let live = true;
    void Promise.all([api(role).GET("/v1/approvals"), api(role).GET("/v1/discord/link-requests")])
      .then(([a, l]) => live && setN((a.data ?? []).filter((r) => r.status === "pending" && !(Date.parse(r.expires_at) <= Date.now())).length + (Array.isArray(l.data) ? l.data.length : 0)))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [role, pulse]);
  return n;
}

const meOf = (d: { role: string; display_name: string; via_tailscale?: boolean }): Me =>
  ({ role: d.role, name: d.display_name, away: d.role === "owner" && d.via_tailscale === false });

export function Shell() {
  const [me, setMeState] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [page, setPage] = useState<Page>("chat");
  const [menu, setMenu] = useState(false);
  const [routine, setRoutine] = useState<Draft | null>(null); // handed from a chat card to the editor
  const waiting = useWaiting(me);
  const [note, setNote] = useState<string | null>(null);
  const [removed, setRemoved] = useState(false);
  const [unreachable, setUnreachable] = useState(false);
  const [offerKey, setOfferKey] = useState(false);
  const lost = useRef(false); // this account is not part of the house

  useEffect(() => {
    const off = onSignedOut((why) => {
      if (why === "removed") return setRemoved(true); // the token is kept: it still gets the export
      if (why === "unknown") {
        lost.current = true;
        void signOut();
      }
      setNote(why === "unknown" ? NO_ACCESS : "Signed out. Sign in again.");
      setMeState(null);
    });
    void load();
    return off;
  }, []);

  // Tailscale is switched on and off outside this tab: ask again each time it comes back
  useEffect(() => {
    const again = () => {
      if (session.signedIn()) void api().GET("/v1/me").then(({ data }) => data && setMeState(meOf(data))).catch(() => {});
    };
    window.addEventListener("focus", again);
    return () => window.removeEventListener("focus", again);
  }, []);

  async function load() {
    setUnreachable(false);
    try {
      if (!(await signedIn())) {
        setMeState(getMe());
        return setReady(true);
      }
      const { data } = await api().GET("/v1/me");
      if (data) {
        const mine = meOf(data);
        setMeState(mine);
        const after = window.sessionStorage.getItem("yeti.after");
        window.sessionStorage.removeItem("yeti.after");
        if (after) {
          const { page: to, note: said } = JSON.parse(after) as { page: Page; note?: string };
          setPage(to);
          setNote(said ?? null);
        } else if (mine.role !== "guest") {
          const [phones, keys] = await Promise.all([api().GET("/v1/devices"), api().GET("/v1/passkeys")]);
          setOfferKey(!!phones.data && !!keys.data && !hasMethod(phones.data, keys.data.items ?? []));
        }
      } else if (session.signedIn() && !lost.current) setUnreachable(true); // a fault at core, not a sign-out
      setReady(true);
    } catch {
      if (session.signedIn()) setUnreachable(true);
      setReady(true);
    }
  }

  if (!ready) return null;
  if (removed) {
    return (
      <main className="signin">
        <h1>You&apos;re moving out</h1>
        <p>The rest of YETI is closed to you. You can still take your notes and memories for 7 days.</p>
        <a className="primary" href="/export">Download my data</a>
        <button type="button" onClick={() => void signOut().then(() => { setRemoved(false); setMeState(null); })}>Sign out</button>
      </main>
    );
  }
  if (unreachable && !me) {
    return (
      <main className="signin">
        <p role="alert">I can&apos;t reach YETI right now.</p>
        <button type="button" onClick={() => void load()}>Try again</button>
        <button type="button" onClick={() => void signOut().then(() => setUnreachable(false))}>Sign out</button>
      </main>
    );
  }
  if (!me) return <SignIn note={note} onPick={(next) => { setNote(null); setMeState(next); }} />;
  const guest = me.role === "guest";
  const shut = !!me.away && OWNER_ONLY.includes(page);
  const view = shut ? null : page;
  const go = (p: Page) => {
    setRoutine(null);
    setPage(p);
    setMenu(false);
  };
  const item = ({ page: p, label, icon: Icon }: Item) => (
    <button key={p} onClick={() => go(p)} aria-current={page === p}>
      <Icon size={18} aria-hidden="true" />
      {label}
      {p === "approvals" && waiting > 0 && <span className="badge">{waiting}</span>}
    </button>
  );
  return (
    <div className="shell">
      <header className="topbar">
        <span className="brand"><Orb state="idle" size={24} />YETI</span>
        <button onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-label={menu ? "Close menu" : "Menu"}>
          {menu ? <X size={18} aria-hidden="true" /> : <Menu size={18} aria-hidden="true" />}
        </button>
      </header>
      <div className={`side${menu ? " open" : ""}`}>
        <div className="brand"><Orb state="idle" size={28} />YETI</div>
        <nav aria-label="Main">
          {guest ? item(MAIN[0]) : MAIN.filter((i) => me.role === "owner" || !OWNER_ONLY.includes(i.page)).map(item)}
          {!guest && (
            <>
              <div className="nav-caption">House</div>
              {HOUSE.filter((i) => me.role === "owner" || !OWNER_ONLY.includes(i.page)).map(item)}
            </>
          )}
        </nav>
        {!guest && item({ page: "settings", label: "Settings", icon: SlidersHorizontal })}
        <div className="me">
          <span className="avatar" aria-hidden="true">{me.name.slice(0, 1)}</span>
          <strong>{me.name}</strong>
          <span className="muted">{me.role}</span>
          <button onClick={() => {
            const account = session.signedIn();
            void signOut().then(() => { setNote(account ? "Signed out." : null); setMeState(null); setPage("chat"); setMenu(false); });
          }}>{session.signedIn() ? "Sign out" : "Switch user"}</button>
        </div>
      </div>
      <div className="content">
        {guest && <p className="guest-banner">You are a guest. You can chat with YETI and nothing else.</p>}
        {!guest && <Toasts me={me} />}
        {note && <p role="status" className="muted">{note}</p>}
        {offerKey && page !== "approvals" && (
          <p className="guest-banner">
            This browser can&apos;t approve anything yet. <button onClick={() => { setOfferKey(false); go("approvals"); }}>Add its passkey</button>
          </p>
        )}
        {shut && <Shut />}
        {view === "chat" && <Chat me={me} onEdit={(d) => { setRoutine(d); setPage("routines"); }} />}
        {view === "today" && <TodayScreen me={me} />}
        {view === "home" && <Home me={me} />}
        {view === "routines" && <Lights me={me} edit={routine} />}
        {view === "media" && <Media me={me} />}
        {view === "approvals" && <Approvals me={me} />}
        {view === "history" && <History me={me} />}
        {view === "notes" && <Notes me={me} />}
        {view === "reminders" && <Reminders me={me} />}
        {view === "lists" && <Lists me={me} />}
        {view === "memory" && <Memory me={me} />}
        {view === "proposals" && <Proposals me={me} />}
        {view === "settings" && <Settings me={me} />}
        {view === "people" && <People me={me} />}
        {view === "wardrobe" && me.role === "owner" && <Wardrobe me={me} />}
        {view === "connectors" && <Connectors me={me} />}
        {view === "services" && me.role === "owner" && <Services me={me} />}
        {view === "system" && me.role === "owner" && <System me={me} />}
        {view === "usage" && me.role === "owner" && <Usage me={me} />}
      </div>
    </div>
  );
}

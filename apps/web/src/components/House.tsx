"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import { backupLine, timetableAge, timetableState } from "@yeti/api-client";
import type { Me } from "@/session";

type Row = components["schemas"]["ServiceRow"];
type ServicesData = components["schemas"]["Services"];
type SystemData = components["schemas"]["System"];
type UsageData = components["schemas"]["Usage"];

const FAILED = "I couldn't read that from the server.";
const STATE: Record<string, string> = { fake: "Made-up data", live: "Connected", "live (read-only)": "Connected, read-only", "off (no credential)": "Not set up", "off (unreachable)": "Unreachable" };

function useRead<T>(read: () => Promise<{ data?: T }>) {
  const [data, setData] = useState<T | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const load = useCallback(async () => {
    try {
      const got = await read();
      if (got.data) setData(got.data);
      setNote(got.data ? null : FAILED);
    } catch {
      setNote("I can't reach the server.");
    }
  }, [read]);
  useEffect(() => void load(), [load]);
  return { data, note, load };
}

const CHECK_FAILED = "Check again didn't work. What you see is from before.";

function Head({ title, sub, children }: { title: string; sub: string; children?: React.ReactNode }) {
  return (
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        <p className="muted">{sub}</p>
      </div>
      {children}
    </div>
  );
}

function Connected({ rows }: { rows: Row[] }) {
  return (
    <ul className="rows">
      {rows.map((r) => (
        <li key={r.name} className="row">
          <div className="grow"><strong>{r.name}</strong> <span className="muted">{r.host ?? ""}</span></div>
          <span className={`chip${r.connected ? " ok" : r.state.startsWith("off") ? " warn-chip" : ""}`}>{STATE[r.state] ?? r.state}</span>
        </li>
      ))}
    </ul>
  );
}

export function Services({ me }: { me: Me }) {
  const { data, note, load } = useRead<ServicesData>(useCallback(() => api(me.role).GET("/v1/services"), [me.role]));
  const [failed, setFailed] = useState(false);
  // the keys are in Vaultwarden: checking again re-reads them and probes each service
  async function check() {
    const done = await api(me.role).POST("/v1/admin/credentials/reload").then((r) => !!r.data, () => false);
    await load();
    setFailed(!done);
  }
  return (
    <section className="wide">
      <Head title="Services" sub="Apps on your boxes that YETI can use. Keys live in your Vaultwarden YETI collection."><button onClick={() => void check()}>Check again</button></Head>
      {note && <p role="status" className="notice">{note}</p>}
      {failed && <p role="alert" className="notice">{CHECK_FAILED}</p>}
      {data && (
        <div className="stack">
          <section className="card" aria-label="Found, not connected">
            <h2>Found, not connected {data.demo && <span className="demo">(demo data)</span>}</h2>
            {!data.scan_available && <p className="muted">Scanning the boxes isn&apos;t available yet.</p>}
            <ul className="rows">
              {data.found.map((f) => (
                <li key={f.name} className="row">
                  <div className="grow"><strong>{f.name}</strong> <span className="muted">{f.box} · port {f.port}</span></div>
                </li>
              ))}
            </ul>
          </section>
          <section className="card" aria-label="Services">
            <h2>Services</h2>
            <Connected rows={data.connectors} />
          </section>
        </div>
      )}
    </section>
  );
}

function TimetableCard({ me, t, load }: { me: Me; t: SystemData["timetable"]; load: () => Promise<void> }) {
  const [failed, setFailed] = useState(false);
  const checking = !!t?.checking;
  useEffect(() => {
    if (!checking) return;
    const poll = setInterval(() => void load(), 2000);
    return () => clearInterval(poll);
  }, [checking, load]);
  const refresh = async () => {
    const started = await api(me.role).POST("/v1/system/timetable/refresh").then((r) => !!r.data, () => false);
    setFailed(!started);
    await load();
  };
  return (
    <section className="card" aria-label="Bus and Luas timetable">
      <h2>Bus and Luas timetable</h2>
      <ul className="rows">
        <li className="row">
          <div className="grow">{timetableAge(t)}</div>
          <span role="status" className={`chip${t?.result === "failed" && !checking ? " warn-chip" : ""}`}>{timetableState(t)}</span>
        </li>
      </ul>
      {failed && <p role="alert" className="notice">The check didn’t start.</p>}
      {t?.mode === "live" && <button disabled={checking} onClick={() => void refresh()}>Refresh timetable</button>}
    </section>
  );
}

export function System({ me }: { me: Me }) {
  const { data, note, load } = useRead<SystemData>(useCallback(() => api(me.role).GET("/v1/system"), [me.role]));
  return (
    <section className="wide">
      <Head title="System" sub="What YETI itself depends on. Upgrades and restarts stay in the terminal."><button onClick={() => void load()}>Check again</button></Head>
      {note && <p role="status" className="notice">{note}</p>}
      {data && (
        <div className="stack">
          <section className="card" aria-label="Checks">
            <h2>Checks</h2>
            <ul className="rows">
              {data.checks.map((c) => (
                <li key={c.name} className="row">
                  <div className="grow">{c.name}</div>
                  <span className={`chip ${c.up ? "ok" : "warn-chip"}`}>{c.up ? "Up" : "Down"}</span>
                </li>
              ))}
            </ul>
          </section>
          <section className="card" aria-label="Backups">
            <h2>Backups</h2>
            <ul className="rows">
              <li className="row">
                <div className="grow">Last backup</div>
                <span className={`chip${data.backup?.ok ? " ok" : data.backup ? " warn-chip" : ""}`}>{backupLine(data.backup)}</span>
              </li>
            </ul>
          </section>
          <TimetableCard me={me} t={data.timetable} load={load} />
          <section className="card" aria-label="Connectors">
            <h2>Connectors</h2>
            <Connected rows={data.connectors} />
          </section>
        </div>
      )}
    </section>
  );
}

// the gateway keeps one running total per key, not a figure for the month
const SPEND_NOTE = "YETI’s key, since its budget was last reset. Not only this month.";
const money = (v: number) => `$${v.toFixed(2)}`; // LiteLLM counts in US dollars

export function Usage({ me }: { me: Me }) {
  const { data, note } = useRead<UsageData>(useCallback(() => api(me.role).GET("/v1/usage"), [me.role]));
  const month = data && new Date(`${data.month}-15`).toLocaleDateString("en-IE", { month: "long", year: "numeric" });
  return (
    <section className="wide">
      <Head title="Usage" sub={month ? `${month}. Counts only, never what was said.` : "Counts only, never what was said."} />
      {note && <p role="status" className="notice">{note}</p>}
      {data && (
        <div className="stack">
          <div className="list-grid">
            <div className="card"><span className="caption">LiteLLM spend</span><h2>{data.spend_usd == null ? "Not available" : money(data.spend_usd)}</h2>{data.budget_usd != null && <p className="muted">of {money(data.budget_usd)}</p>}<p className="muted">{SPEND_NOTE}</p></div>
            <div className="card"><span className="caption">Requests this month</span><h2>{data.turns}</h2><p className="muted">{data.private_turns} private, kept in the house</p></div>
          </div>
          <section className="card" aria-label="By role">
            <h2>By role</h2>
            {data.roles.length === 0 && <p className="muted">Nothing yet this month.</p>}
            <ul className="rows">
              {data.roles.map((r) => (
                <li key={r.role} className="row"><code className="grow">{r.role}</code><span>{r.turns}</span></li>
              ))}
            </ul>
          </section>
        </div>
      )}
    </section>
  );
}

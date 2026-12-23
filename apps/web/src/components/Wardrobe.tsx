"use client";

import { RefreshCw } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";
import { ItemPhoto, OpinionLine, Outfit, type OutfitSet, VerdictChip } from "./Outfit";

type Data = components["schemas"]["WardrobeOut"];
type Item = components["schemas"]["WardrobeItem"];
type Past = components["schemas"]["History"];
type Patch = components["schemas"]["ClothingPatch"];

const GROUPS = [["all", "All"], ["tops", "Tops"], ["trousers", "Trousers"], ["shoes", "Shoes"], ["layers", "Layers"]] as const;
const TOGGLES = [["office_days", "On office days"], ["before_events", "Before calendar events"], ["every_morning", "Every morning"]] as const;
const FIELDS = [["name", "Name"], ["category", "Category"], ["subtype", "Type"], ["colour", "Colour"], ["season", "Season"], ["formality", "Formality"]] as const;
const ADD_HINT = "To add clothes, take a photo of one item, then add it to “Clothes” in Immich.";
const day = (iso: string) => new Date(iso).toLocaleDateString("en-IE", { weekday: "short", day: "numeric", month: "short" });

function why(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : "That didn't work.";
}

/** A new item from Immich: its cut-out is checked once, here. */
function Pending({ role, item, others, version, resolve, cut }: { role: string; item: Item; others: Item[]; version: string; resolve: (body: components["schemas"]["Resolve"]) => void; cut: (how: "use_crop" | "redo") => void }) {
  const [target, setTarget] = useState(item.possible_same_as ?? "");
  return (
    <li className="card" aria-label={item.name}>
      <ItemPhoto role={role} id={item.id} name={item.name} version={`${item.cutout}${version}`} />
      {item.uncertain.length > 0 && <p className="muted">Not sure of: {item.uncertain.join(", ")}.</p>}
      <div className="acts">
        <button type="button" className="primary" onClick={() => resolve({ action: "accept" })}>Accept</button>
        <button type="button" onClick={() => resolve({ action: "discard" })}>Discard</button>
      </div>
      <label>
        Same as…
        <select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">Choose an item</option>
          {others.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
        </select>
      </label>
      <div className="acts">
        <button type="button" disabled={!target} onClick={() => resolve({ action: "same", target })}>Same item</button>
        <button type="button" onClick={() => cut("use_crop")}>Use the photo instead</button>
        <button type="button" onClick={() => cut("redo")}>Cut out again</button>
      </div>
    </li>
  );
}

export function Wardrobe({ me }: { me: Me }) {
  const [data, setData] = useState<Data | null>(null);
  const [past, setPast] = useState<Past | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [group, setGroup] = useState<string>("all");
  const [tab, setTab] = useState<"outfits" | "verdicts">("outfits");
  const [outfit, setOutfit] = useState<OutfitSet | null>(null);
  const [occasion, setOccasion] = useState("");
  const [editing, setEditing] = useState<{ item: Item; changed: Record<string, string> } | null>(null);
  const [redone, setRedone] = useState(0);

  const [busy, setBusy] = useState(false);
  const running = useRef(false); // state alone lets a second tap through before the redraw

  const load = useCallback(async () => {
    try {
      const res = await api(me.role).GET("/v1/wardrobe");
      if (!res.data) return setNote(why(res.error));
      setData(res.data);
      const history = await api(me.role).GET("/v1/wardrobe/history");
      if (history.data) setPast(history.data);
    } catch {
      setNote("I can't reach the server.");
    }
  }, [me.role]);
  useEffect(() => void load(), [load]);
  // shortcut: the Engine cuts out after it replies, so read once more; a slower one shows next visit
  const later = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(later.current), []);
  const readAgain = () => {
    clearTimeout(later.current);
    later.current = setTimeout(() => void load(), 20_000);
  };

  async function once(run: () => Promise<unknown>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setNote(null);
    try {
      await run();
    } catch {
      setNote("I can't reach the server.");
    } finally {
      running.current = false;
      setBusy(false);
    }
  }

  const patch = (item_id: string, body: Patch) =>
    once(async () => {
      const res = await api(me.role).PATCH("/v1/wardrobe/items/{item_id}", { params: { path: { item_id } }, body });
      if (!res.data) return setNote(why(res.error));
      setEditing(null);
      setRedone((n) => n + 1);
      await load();
      if ("cutout" in body) readAgain();
    });

  const resolve = (item_id: string, body: components["schemas"]["Resolve"]) =>
    once(async () => {
      const res = await api(me.role).POST("/v1/wardrobe/items/{item_id}/resolve", { params: { path: { item_id } }, body });
      if (!res.data) return setNote(why(res.error));
      await load();
    });

  const sync = () =>
    once(async () => {
      const res = await api(me.role).POST("/v1/wardrobe/sync");
      if (!res.data) return setNote(why(res.error));
      await load();
      setNote(res.data.text);
      readAgain();
    });

  const suggest = () =>
    once(async () => {
      const res = await api(me.role).POST("/v1/wardrobe/outfits", { body: { occasion } });
      if (!res.data) return setNote(why(res.error));
      setOutfit(res.data);
    });

  const toggle = (key: (typeof TOGGLES)[number][0], on: boolean) =>
    once(async () => {
      const res = await api(me.role).PATCH("/v1/wardrobe/settings", { body: { [key]: on } });
      if (res.data) setData((d) => d && { ...d, suggest: res.data });
      else setNote(why(res.error));
    });

  const pending = data?.items.filter((i) => i.status === "pending") ?? [];
  const mine = data?.items.filter((i) => i.status === "active" || i.status === "out") ?? [];
  const shown = mine.filter((i) => group === "all" || i.group === group);
  const save = () => editing && void patch(editing.item.id, { overrides: editing.changed });

  return (
    <section className="wide">
      <div className="page-head">
        <div>
          <h1>Wardrobe</h1>
          <p className="muted">
            From your Immich album “Clothes”, through the Wardrobe Engine.{data && ` ${mine.length} items.`}
            {data?.demo && <span className="demo"> (demo data)</span>}
          </p>
          <p className="muted">{ADD_HINT}</p>
        </div>
        <button type="button" className="primary" disabled={busy} onClick={() => void sync()}>
          <RefreshCw size={16} aria-hidden="true" />Sync
        </button>
      </div>
      {busy && <p role="status" className="muted">Working…</p>}
      {note && <p role="status" className="notice">{note}</p>}
      {editing && (
        <form className="card editor" aria-label={editing.item.name} onSubmit={(e) => { e.preventDefault(); save(); }}>
          <h2>{editing.item.name}</h2>
          <div className="garments"><ItemPhoto role={me.role} id={editing.item.id} name={editing.item.name} /></div>
          {FIELDS.map(([key, text]) => (
            <label key={key}>
              {text}
              <input required={key in editing.changed} maxLength={60} value={editing.changed[key] ?? editing.item[key]} onChange={(e) => setEditing({ ...editing, changed: { ...editing.changed, [key]: e.target.value } })} />
            </label>
          ))}
          <div className="acts">
            {/* only what he changed: an override wins over the Engine's own tag for good */}
            <button type="submit" className="primary" disabled={busy || Object.keys(editing.changed).length === 0}>Save tags</button>
            <button type="button" disabled={busy} onClick={() => void patch(editing.item.id, { status: editing.item.status === "out" ? "back" : "out" })}>{editing.item.status === "out" ? "Back" : "In the wash"}</button>
            <button type="button" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </form>
      )}
      {data && (
        <div className="list-grid">
          <div className="stack">
            {pending.length > 0 && (
              <section aria-label="New from Immich" className="stack">
                <h2>New from Immich</h2>
                <ul className="garments incoming">
                  {pending.map((i) => <Pending key={i.id} role={me.role} item={i} others={mine} version={String(redone)} resolve={(body) => void resolve(i.id, body)} cut={(cutout) => void patch(i.id, { cutout })} />)}
                </ul>
              </section>
            )}
            {data.items.length === 0 && <p className="card">No clothes yet. {ADD_HINT}</p>}
            <div className="tabs" role="tablist" aria-label="Kind">
              {GROUPS.map(([value, text]) => (
                <button key={value} type="button" role="tab" aria-selected={group === value} onClick={() => setGroup(value)}>{text}</button>
              ))}
            </div>
            <ul className="garments" aria-label="Items">
              {shown.map((i) => (
                <li key={i.id}>
                  <button type="button" aria-label={`Edit ${i.name}`} onClick={() => setEditing({ item: i, changed: {} })}>
                    <ItemPhoto role={me.role} id={i.id} name={i.name} version={`${i.cutout}${redone}`} />
                    {i.status === "out" && <span className="chip warn-chip">In the wash</span>}
                  </button>
                </li>
              ))}
            </ul>
            <section aria-label="History" className="stack">
              <h2>History</h2>
              <div className="tabs" role="tablist" aria-label="History">
                <button type="button" role="tab" aria-selected={tab === "outfits"} onClick={() => setTab("outfits")}>Outfits</button>
                <button type="button" role="tab" aria-selected={tab === "verdicts"} onClick={() => setTab("verdicts")}>Verdicts</button>
              </div>
              {tab === "outfits" && (
                <>
                  {past?.outfit_sets.length === 0 && <p className="muted">None yet.</p>}
                  {past?.outfit_sets.map((s) => (
                    <div key={s.set_id} className="card">
                      <span className="caption">{day(s.created_at)} · {s.source} · set {s.set_id}{s.previous_set_id ? `, after set ${s.previous_set_id}` : ""}</span>
                      <p>{s.request}</p>
                      {s.outfits.map((o) => (
                        <p key={o.suggestion_id}>{o.worn && <span className="chip ok">Worn</span>} {o.items.map((i) => i.name).join(", ")}</p>
                      ))}
                    </div>
                  ))}
                </>
              )}
              {tab === "verdicts" && (
                <>
                  {past?.verdicts.length === 0 && <p className="muted">None yet.</p>}
                  {past?.verdicts.map((v) => (
                    <div key={v.id} className="card">
                      <span className="caption">{day(v.created_at)}{v.decision ? ` · ${v.decision}` : ""}</span>
                      <p><VerdictChip verdict={v.first_verdict} /> {v.product_name}</p>
                      {v.second_opinions.map((o) => <OpinionLine key={o.requested_at} opinion={o} />)}
                    </div>
                  ))}
                </>
              )}
            </section>
          </div>
          <div className="stack">
            <section className="card" aria-label="Suggest an outfit">
              <span className="caption">Suggest an outfit</span>
              <label>
                For
                <input value={occasion} maxLength={200} placeholder="today" onChange={(e) => setOccasion(e.target.value)} />
              </label>
              <button type="button" className="primary" disabled={busy} onClick={() => void suggest()}>Suggest</button>
              {TOGGLES.map(([key, text]) => (
                <div className="light-head" key={key}>
                  <span>{text}</span>
                  <button type="button" role="switch" aria-label={text} aria-checked={data.suggest[key]} className={`toggle${data.suggest[key] ? " on" : ""}`} onClick={() => void toggle(key, !data.suggest[key])} />
                </div>
              ))}
            </section>
            {outfit && <Outfit role={me.role} outfit={outfit} />}
            <section className="card" aria-label="Should I buy this?">
              <span className="caption">Should I buy this?</span>
              <p className="muted">Ask in Chat with the shop’s link, or send a photo to YETI in a Discord DM.</p>
            </section>
          </div>
        </div>
      )}
    </section>
  );
}

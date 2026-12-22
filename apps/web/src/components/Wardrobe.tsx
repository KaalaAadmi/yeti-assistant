"use client";

import { Camera } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { api } from "@/api/client";
import type { components } from "@yeti/api-client";
import type { Me } from "@/session";
import { ItemPhoto, Outfit } from "./Outfit";

type Data = components["schemas"]["WardrobeOut"];
type Item = components["schemas"]["WardrobeItem"];
type Tags = components["schemas"]["Tags"];

const GROUPS = [["all", "All"], ["tops", "Tops"], ["trousers", "Trousers"], ["shoes", "Shoes"], ["layers", "Layers"]] as const;
const TOGGLES = [["office_days", "On office days"], ["before_events", "Before calendar events"], ["every_morning", "Every morning"]] as const;
const FIELDS = [["kind", "Type"], ["colour", "Colour"], ["season", "Season"], ["formality", "Formality"]] as const;
const MAX = 8 * 1024 * 1024;

const base64 = (file: File) =>
  new Promise<string>((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => fail(reader.error);
    reader.readAsDataURL(file);
  });

function why(error: unknown): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : "That didn't work.";
}

function TagForm({ name, tags, change, submit, label, cancel, busy, picture }: { picture: ReactNode; busy: boolean; name: string; tags: Tags; change: (t: Tags) => void; submit: () => void; label: string; cancel: () => void }) {
  return (
    <form
      className="card editor"
      aria-label={name}
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <h2>{name}</h2>
      <div className="garments">{picture}</div>
      {FIELDS.map(([key, text]) => (
        <label key={key}>
          {text}
          <input required maxLength={30} value={tags[key] ?? ""} onChange={(e) => change({ ...tags, [key]: e.target.value })} />
        </label>
      ))}
      <div className="acts">
        <button type="submit" className="primary" disabled={busy}>{label}</button>
        <button type="button" onClick={cancel}>Cancel</button>
      </div>
    </form>
  );
}

export function Wardrobe({ me }: { me: Me }) {
  const [data, setData] = useState<Data | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [group, setGroup] = useState<string>("all");
  const [adding, setAdding] = useState<{ photo: string; tags: Tags } | null>(null);
  const [editing, setEditing] = useState<{ item: Item; tags: Tags } | null>(null);

  const [busy, setBusy] = useState(false);
  const running = useRef(false); // state alone lets a second tap through before the redraw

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

  const load = useCallback(async () => {
    try {
      const res = await api(me.role).GET("/v1/wardrobe");
      if (res.data) setData(res.data);
      else setNote(why(res.error));
    } catch {
      setNote("I can't reach the server.");
    }
  }, [me.role]);
  useEffect(() => void load(), [load]);

  async function withPhoto(input: HTMLInputElement, run: (photo: string) => Promise<void>) {
    const file = input.files?.[0];
    input.value = ""; // the same photo can be picked again
    if (!file) return;
    if (file.size > MAX) return setNote("That photo is too large. 8 MB at most.");
    await once(async () => run(await base64(file)));
  }

  const tag = (photo: string) =>
    api(me.role)
      .POST("/v1/wardrobe/tags", { body: { photo } })
      .then((res) => (res.data ? setAdding({ photo, tags: res.data }) : setNote(why(res.error))));

  const judge = (photo: string) =>
    api(me.role)
      .POST("/v1/wardrobe/verdicts", { body: { photo } })
      .then((res) => (res.data ? load() : setNote(why(res.error))));

  const save = () =>
    once(async () => {
      if (!adding) return;
      const res = await api(me.role).POST("/v1/wardrobe/items", { body: adding });
      if (!res.data) return setNote(why(res.error));
      setAdding(null);
      await load();
    });

  const retag = () =>
    once(async () => {
      if (!editing) return;
      const res = await api(me.role).PATCH("/v1/wardrobe/items/{item_id}", { params: { path: { item_id: editing.item.id } }, body: editing.tags });
      if (!res.data) return setNote(why(res.error));
      setEditing(null);
      await load();
    });

  const toggle = (key: (typeof TOGGLES)[number][0], on: boolean) =>
    once(async () => {
      const res = await api(me.role).PATCH("/v1/wardrobe/settings", { body: { [key]: on } });
      if (res.data) setData((d) => d && { ...d, suggest: res.data });
      else setNote(why(res.error));
    });

  const shown = data?.items.filter((i) => group === "all" || i.group === group) ?? [];
  return (
    <section className="wide">
      <div className="page-head">
        <div>
          <h1>Wardrobe</h1>
          <p className="muted">
            From your Immich album “Clothes”, through the Wardrobe Engine.{data && ` ${data.items.length} items.`}
            {data?.demo && <span className="demo"> (demo data)</span>}
          </p>
        </div>
        <label className="button primary">
          <Camera size={16} aria-hidden="true" />Add an item
          <input type="file" accept="image/jpeg,image/png" className="hidden-file" aria-label="Add an item" onChange={(e) => void withPhoto(e.target, tag)} />
        </label>
      </div>
      {busy && <p role="status" className="muted">Working…</p>}
      {note && <p role="status" className="notice">{note}</p>}
      {adding && <TagForm busy={busy} picture={<img className="preview" src={`data:image/jpeg;base64,${adding.photo}`} alt="The photo" />} name="Add an item" tags={adding.tags} change={(tags) => setAdding({ ...adding, tags })} submit={() => void save()} label="Save to “Clothes”" cancel={() => setAdding(null)} />}
      {editing && <TagForm busy={busy} picture={<ItemPhoto role={me.role} id={editing.item.id} name={editing.item.name} />} name={editing.item.name} tags={editing.tags} change={(tags) => setEditing({ ...editing, tags })} submit={() => void retag()} label="Save tags" cancel={() => setEditing(null)} />}
      {data && (
        <div className="list-grid">
          <div className="stack">
            <Outfit role={me.role} outfit={data.outfit} />
            <div className="tabs" role="tablist" aria-label="Kind">
              {GROUPS.map(([value, text]) => (
                <button key={value} type="button" role="tab" aria-selected={group === value} onClick={() => setGroup(value)}>{text}</button>
              ))}
            </div>
            <ul className="garments" aria-label="Items">
              {shown.map((i) => (
                <li key={i.id}>
                  <button type="button" aria-label={`Edit ${i.name}`} onClick={() => setEditing({ item: i, tags: { kind: i.kind, colour: i.colour, season: i.season, formality: i.formality } })}>
                    <ItemPhoto role={me.role} id={i.id} name={i.name} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
          <div className="stack">
            <section className="card" aria-label="Suggest an outfit">
              <span className="caption">Suggest an outfit</span>
              {TOGGLES.map(([key, text]) => (
                <div className="light-head" key={key}>
                  <span>{text}</span>
                  <button type="button" role="switch" aria-label={text} aria-checked={data.suggest[key]} className={`toggle${data.suggest[key] ? " on" : ""}`} onClick={() => void toggle(key, !data.suggest[key])} />
                </div>
              ))}
            </section>
            <section className="card" aria-label="Recent verdicts">
              <span className="caption">Recent verdicts</span>
              {data.verdicts.length === 0 && <p className="muted">None yet.</p>}
              {data.verdicts.map((v, n) => (
                <p key={n}>
                  <span className={`chip${v.buy ? " ok" : " warn-chip"}`}>{v.buy ? "Buy" : "Skip"}</span> {v.why}
                </p>
              ))}
              <label className="button">
                Should I buy this?
                <input type="file" accept="image/jpeg,image/png" className="hidden-file" aria-label="Should I buy this?" onChange={(e) => void withPhoto(e.target, judge)} />
              </label>
            </section>
          </div>
        </div>
      )}
    </section>
  );
}

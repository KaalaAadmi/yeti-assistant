"use client";

import { Check, Shirt } from "lucide-react";
import { useRef, useState } from "react";

import { api } from "@/api/client";
import { Shut } from "./Away";
import { usePhoto } from "@/usePhoto";
import type { components, VerdictCard } from "@yeti/api-client";

/** Core's own plain reason; a list of validation errors is not one. */
export function why(error: unknown, otherwise = "That didn't work."): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : otherwise;
}

export type OutfitSet = components["schemas"]["OutfitSet"];
type Opinion = components["schemas"]["Opinion"];

const OFFLINE = "I can't reach the server.";

export function ItemPhoto({ role, id, name, kind, version }: { role: string; id: string; name: string; kind?: "cutout" | "crop"; version?: string }) {
  const src = usePhoto(role, { item: id, kind }, version);
  return (
    <figure className="garment">
      {src ? <img src={src} alt={name} /> : <span aria-hidden="true" />}
      <figcaption>{name}</figcaption>
    </figure>
  );
}

function Collage({ role, file, names }: { role: string; file: string; names: string }) {
  const src = usePhoto(role, { collage: file });
  return src ? <img className="collage" src={src} alt={`Collage: ${names}`} /> : null;
}

/** One at a time: a second tap before the redraw must not send twice. */
function useOnce() {
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const running = useRef(false);
  async function once(run: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setNote(null);
    try {
      await run();
    } catch {
      setNote(OFFLINE);
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, note, setNote, once };
}

/** A set of outfits: on the Wardrobe page, on Today and under a chat reply. */
export function Outfit({ role, outfit, away }: { role: string; outfit: OutfitSet; away?: boolean }) {
  // "Another set" shows the new one in place, until the server sends a different set
  const [moved, setMoved] = useState<{ from: number; set: OutfitSet } | null>(null);
  const shown = moved?.from === outfit.set_id ? moved.set : outfit;
  const { busy, note, setNote, once } = useOnce();
  const [worn, setWorn] = useState<number[]>([]);
  const [spent, setSpent] = useState<number | null>(null); // the set with nothing after it

  const wore = (suggestion_id: number) =>
    once(async () => {
      const { response } = await api(role).POST("/v1/wardrobe/worn", { body: { suggestion_id } });
      setNote(response.ok ? "Noted." : "That didn't save.");
      if (response.ok) setWorn((w) => [...w, suggestion_id]);
    });

  const another = () =>
    once(async () => {
      const { data } = await api(role).POST("/v1/wardrobe/outfits/{set_id}/another", { params: { path: { set_id: shown.set_id } } });
      if (!data) setNote("I couldn't get another set.");
      else if (data.outfits.length) setMoved({ from: outfit.set_id, set: data });
      else {
        setSpent(shown.set_id);
        setNote(data.text);
      }
    });

  return (
    <article className="card outfit" aria-label="Outfit">
      <h2><Shirt size={20} aria-hidden="true" /><span>{shown.title}</span></h2>
      {shown.outfits.length === 0 && <p>{shown.text}</p>}
      {shown.outfits.map((o) => {
        const names = o.items.map((i) => i.name).join(", ");
        return (
          <section key={o.suggestion_id} aria-label={`Outfit ${o.rank}`} className="stack">
            {o.collage ? <Collage role={role} file={o.collage} names={names} /> : <div className="garments">{o.items.map((i) => <ItemPhoto key={i.id} role={role} id={i.id} name={i.name} />)}</div>}
            <p><strong>{o.rank}.</strong> {names}</p>
            {o.why && <p className="muted">{o.why}</p>}
            {!away && <div className="acts">
              <button type="button" className="primary" disabled={busy || worn.includes(o.suggestion_id)} onClick={() => void wore(o.suggestion_id)}><Check size={16} aria-hidden="true" />{worn.includes(o.suggestion_id) ? "Worn" : "Wore this"}</button>
            </div>}
          </section>
        );
      })}
      {shown.demo && <span className="demo">(demo data)</span>}
      {note && <p role="status" className="muted">{note}</p>}
      {away && <Shut />}
      {!away && shown.outfits.length > 0 && spent !== shown.set_id && (
        <div className="acts">
          <button type="button" disabled={busy} onClick={() => void another()}>Another set</button>
        </div>
      )}
    </article>
  );
}

export function VerdictChip({ verdict }: { verdict: string }) {
  return <span className={`chip${verdict === "buy" ? " ok" : " warn-chip"}`}>{verdict === "buy" ? "Buy" : verdict === "skip" ? "Skip" : verdict}</span>;
}

export function OpinionLine({ opinion }: { opinion: Opinion }) {
  return (
    <p>
      Second opinion: <VerdictChip verdict={opinion.verdict} /> <strong>{opinion.agree ? "agrees" : "disagrees"}</strong>. {opinion.reason}
    </p>
  );
}

/** The local verdict, with Bought, Skipped and the second opinion, which only this tap asks for. */
export function Verdict({ role, check, away }: { role: string; check: Omit<VerdictCard, "kind" | "text">; away?: boolean }) {
  const [opinion, setOpinion] = useState<Opinion | null>(null);
  const [decided, setDecided] = useState<string | null>(null);
  const { busy, note, setNote, once } = useOnce();
  const path = { check_id: check.id };

  const ask = () =>
    once(async () => {
      const { data, error } = await api(role).POST("/v1/wardrobe/buy-checks/{check_id}/second-opinion", { params: { path } });
      if (data) setOpinion(data);
      else setNote(why(error, "I couldn't get a second opinion."));
    });

  const decide = (decision: "bought" | "skipped") =>
    once(async () => {
      const { response } = await api(role).POST("/v1/wardrobe/buy-checks/{check_id}/decision", { params: { path }, body: { decision } });
      if (response.ok) setDecided(decision);
      else setNote("That didn't save.");
    });

  return (
    <article className="card outfit" aria-label="Verdict">
      <h2><Shirt size={20} aria-hidden="true" /><span>{check.name}</span></h2>
      <p><VerdictChip verdict={check.verdict} /> {check.reason}</p>
      {opinion && <OpinionLine opinion={opinion} />}
      {check.demo && <span className="demo">(demo data)</span>}
      {note && <p role="status" className="muted">{note}</p>}
      {away ? (
        <Shut />
      ) : decided ? (
        <p role="status" className="muted">Noted: {decided}.</p>
      ) : (
        <div className="acts">
          <button type="button" disabled={busy} onClick={() => void decide("bought")}>Bought</button>
          <button type="button" disabled={busy} onClick={() => void decide("skipped")}>Skipped</button>
        </div>
      )}
      {!away && !opinion && (
        <div className="stack">
          <button type="button" disabled={busy} onClick={() => void ask()}>Second opinion</button>
          <p className="muted">Sends your profile and these photos to a cloud model.</p>
        </div>
      )}
    </article>
  );
}

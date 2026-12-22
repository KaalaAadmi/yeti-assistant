"use client";

import { Check, Shirt } from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { usePhoto } from "@/usePhoto";
import type { components } from "@yeti/api-client";

export type OutfitData = components["schemas"]["Outfit"];

export function ItemPhoto({ role, id, name }: { role: string; id: string; name: string }) {
  const src = usePhoto(role, id);
  return (
    <figure className="garment">
      {src ? <img src={src} alt={name} /> : <span aria-hidden="true" />}
      <figcaption>{name}</figcaption>
    </figure>
  );
}

/** One outfit: on the Wardrobe page, on Today and under a chat reply. */
export function Outfit({ role, outfit }: { role: string; outfit: OutfitData }) {
  const [shown, setShown] = useState(outfit);
  const [option, setOption] = useState(0);
  const [note, setNote] = useState<string | null>(null);
  // a reload that brings the same outfit keeps the option the person chose
  const same = `${outfit.title}|${outfit.why}|${outfit.items.map((i) => i.id).join()}`;
  useEffect(() => {
    setShown(outfit);
    setOption(0);
    setNote(null);
  }, [same]); // eslint-disable-line react-hooks/exhaustive-deps

  async function worn() {
    try {
      const { response } = await api(role).POST("/v1/wardrobe/worn", { body: { item_ids: shown.items.map((i) => i.id) } });
      setNote(response.ok ? "Noted." : "That didn't save.");
    } catch {
      setNote("I can't reach the server.");
    }
  }

  // shortcut: asks for another of today's outfit, so an occasion named in chat is not carried over
  async function another() {
    setNote(null);
    try {
      const { data } = await api(role).GET("/v1/wardrobe", { params: { query: { option: option + 1 } } });
      if (!data) return setNote("I couldn't get another one.");
      setOption(option + 1);
      setShown(data.outfit);
    } catch {
      setNote("I can't reach the server.");
    }
  }

  return (
    <article className="card outfit" aria-label="Outfit">
      <h2><Shirt size={20} aria-hidden="true" /><span>{shown.title}</span></h2>
      <div className="garments">
        {shown.items.map((i) => (
          <ItemPhoto key={i.id} role={role} id={i.id} name={i.name} />
        ))}
      </div>
      <p>{shown.why}</p>
      {shown.demo && <span className="demo">(demo data)</span>}
      {note && <p role="status" className="muted">{note}</p>}
      <div className="acts">
        <button type="button" className="primary" onClick={() => void worn()}><Check size={16} aria-hidden="true" />Wore this</button>
        <button type="button" onClick={() => void another()}>Another option</button>
      </div>
    </article>
  );
}

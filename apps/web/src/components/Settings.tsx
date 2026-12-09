"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";

import { Calendars } from "./Calendars";
import { Location } from "./Location";
import { Mornings } from "./Mornings";

type Style = "composed" | "tired";

export function Settings({ me }: { me: Me }) {
  const [style, setStyle] = useState<Style>("composed");
  const [address, setAddress] = useState("");
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    void api(me.role)
      .GET("/v1/me")
      .then(({ data }) => {
        if (!data) return setNote("Something went wrong on the server. Please try again.");
        setStyle(data.personality);
        setAddress(data.address ?? "");
      });
  }, [me.role]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const { data } = await api(me.role).PATCH("/v1/me/settings", { body: { personality: style, address } });
    setNote(data ? "Saved." : "That form of address isn't allowed. Use letters, spaces, ' - or . only, up to 30.");
  }

  return (
    <section>
      <h1>Settings</h1>
      <p className="muted">These are yours only. YETI answers you in this style.</p>
      {note && <p role="status">{note}</p>}
      <form onSubmit={(e) => void save(e)}>
        <label>
          Style{" "}
          <select aria-label="Style" value={style} onChange={(e) => setStyle(e.target.value as Style)}>
            <option value="composed">Composed</option>
            <option value="tired">Tired</option>
          </select>
        </label>{" "}
        <label>
          Call me{" "}
          <input aria-label="Call me" value={address} maxLength={30} placeholder="your first name" onChange={(e) => setAddress(e.target.value)} />
        </label>{" "}
        <button type="submit">Save</button>
      </form>
      <Location me={me} />
      <Calendars me={me} />
      <Mornings me={me} />
    </section>
  );
}

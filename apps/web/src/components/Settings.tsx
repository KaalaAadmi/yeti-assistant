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
  const [linked, setLinked] = useState(false);

  useEffect(() => {
    void api(me.role)
      .GET("/v1/me")
      .then(({ data }) => {
        if (!data) return setNote("Something went wrong on the server. Please try again.");
        setStyle(data.personality);
        setAddress(data.address ?? "");
        setLinked(data.discord_linked);
      });
  }, [me.role]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    const { data } = await api(me.role).PATCH("/v1/me/settings", { body: { personality: style, address } });
    setNote(data ? "Saved." : "That form of address isn't allowed. Use letters, spaces, ' - or . only, up to 30.");
  }

  async function unlink() {
    const { response } = await api(me.role).DELETE("/v1/me/discord");
    if (response.ok) {
      setLinked(false);
      setNote("Unlinked. Discord treats you as a guest until you link again with /link.");
    } else setNote("That didn't work. Please try again.");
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
      {me.role !== "owner" && (
        <>
          <h2>Discord</h2>
          {linked ? (
            <p>
              Your Discord account is linked. <button onClick={() => void unlink()}>Unlink Discord</button>
            </p>
          ) : (
            <p className="muted">Not linked. Type /link in the house server to link your account.</p>
          )}
        </>
      )}
      <Location me={me} />
      <Calendars me={me} />
      <Mornings me={me} />
    </section>
  );
}

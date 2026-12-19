"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";

import { Calendars } from "./Calendars";
import { Location } from "./Location";
import { Mornings } from "./Mornings";

type Style = "composed" | "tired";

type Device = { id: string; platform: string; person: string; yours: boolean; status?: string };
type NoticeSetting = { kind: string; channel: "phone" | "discord" | "both" };

export function Settings({ me }: { me: Me }) {
  const [style, setStyle] = useState<Style>("composed");
  const [address, setAddress] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [linked, setLinked] = useState(false);
  const [devices, setDevices] = useState<Device[]>([]);
  const [notices, setNotices] = useState<NoticeSetting[]>([]);

  const load = () => {
    void api(me.role)
      .GET("/v1/me")
      .then(({ data }) => {
        if (!data) return setNote("Something went wrong on the server. Please try again.");
        setStyle(data.personality);
        setAddress(data.address ?? "");
        setLinked(data.discord_linked);
      });
    void api(me.role)
      .GET("/v1/devices")
      .then(({ data }) => {
        if (data) setDevices(data as Device[]);
      });
    void api(me.role)
      .GET("/v1/notices/settings")
      .then(({ data }) => {
        if (data) setNotices(data as NoticeSetting[]);
      });
  };

  useEffect(() => {
    load();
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

  async function removeDevice(id: string) {
    const { response } = await api(me.role).DELETE("/v1/devices/{device_id}", { params: { path: { device_id: id } } });
    if (response.ok) {
      setNote("Device removed.");
      load();
    } else setNote("Could not remove device.");
  }

  async function setNoticeChannel(kind: string, channel: "phone" | "discord" | "both") {
    const updated = notices.map((n) => (n.kind === kind ? { ...n, channel } : n));
    setNotices(updated);
    await api(me.role).PATCH("/v1/notices/settings", { body: { settings: [{ kind, channel }] } });
  }

  async function sendTestNotice() {
    const { response } = await api(me.role).POST("/v1/notices/test", { params: { query: { kind: "reminder" } } });
    if (response.ok) setNote("Test notice sent.");
    else setNote("Failed to send test notice.");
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
      <h2>Devices & Passkeys</h2>
      {devices.length === 0 ? (
        <p className="muted">No phones registered for approvals yet.</p>
      ) : (
        <ul>
          {devices.map((d) => (
            <li key={d.id}>
              <strong>{d.platform.toUpperCase()}</strong> ({d.yours ? "Your phone" : d.person}) <span className="muted">· {d.status === "pending" ? "Waiting for approval from your web app" : "Active"}</span>{" "}
              <button onClick={() => void removeDevice(d.id)} aria-label={`Remove device ${d.id}`}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      <h2>Notices</h2>
      <p className="muted">Choose which channel YETI uses for each notice type.</p>
      {notices.map((n) => (
        <div key={n.kind} style={{ marginBottom: "0.5rem" }}>
          <label>
            <strong>{n.kind.replace("_", " ")}: </strong>
            <select aria-label={`${n.kind} channel`} value={n.channel} onChange={(e) => void setNoticeChannel(n.kind, e.target.value as "phone" | "discord" | "both")}>
              <option value="phone">phone</option>
              <option value="discord">discord</option>
              <option value="both">both</option>
            </select>
          </label>
        </div>
      ))}
      <button type="button" onClick={() => void sendTestNotice()}>Send test notice</button>
      <Location me={me} />
      <Calendars me={me} />
      <Mornings me={me} />
    </section>
  );
}

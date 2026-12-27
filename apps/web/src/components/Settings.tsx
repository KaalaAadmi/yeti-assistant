"use client";

import { useEffect, useRef, useState } from "react";
import { OnlyYours } from "./Away";

import { api } from "@/api/client";
import { askedAgain } from "@/auth";
import { type components, isLastMethod, LAST_METHOD } from "@yeti/api-client";
import type { Me } from "@/session";

import { Calendars } from "./Calendars";
import { Location } from "./Location";
import { Mornings } from "./Mornings";
import { PHONE } from "./People";
import { TAP_KEY } from "./Talk";

type Style = "composed" | "tired";

type Device = components["schemas"]["PhoneOut"];
type Passkey = components["schemas"]["PasskeyRow"];
type NoticeSetting = components["schemas"]["NoticeSettingOut"];
type Channel = NoticeSetting["channel"];
const CHANNEL: Record<Channel, string> = { phone: "Phone", discord: "Discord", both: "Both" };
const NOTICE: Record<string, string> = { reminder: "Reminders", brief: "Morning brief", night_before: "Night before", running_late: "Running late" };
const noticeName = (kind: string) => NOTICE[kind] ?? kind.replace(/_/g, " ");

export function Settings({ me }: { me: Me }) {
  const [style, setStyle] = useState<Style>("composed");
  const [address, setAddress] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [linked, setLinked] = useState(false);
  const [devices, setDevices] = useState<Device[]>([]);
  const [passkeys, setPasskeys] = useState<Passkey[]>([]);
  const [lastOne, setLastOne] = useState<string | null>(null);
  const [notices, setNotices] = useState<NoticeSetting[]>([]);
  const [tap, setTap] = useState(false);
  useEffect(() => setTap(localStorage.getItem(TAP_KEY) === "1"), []);

  const readFor = useRef<string | null>(null);
  const loadMine = () => {
    void api(me.role)
      .GET("/v1/me")
      .then(({ data }) => {
        if (!data) return setNote("Something went wrong on the server. Please try again.");
        setStyle(data.personality);
        setAddress(data.address ?? "");
        setLinked(data.discord_linked);
        readFor.current = me.role;
      });
  };
  const load = () => {
    void api(me.role)
      .GET("/v1/devices")
      .then(({ data }) => {
        if (data) setDevices(data);
      });
    void api(me.role)
      .GET("/v1/passkeys")
      .then(({ data }) => setPasskeys(data?.items ?? []));
    void api(me.role)
      .GET("/v1/notices/settings")
      .then(({ data }) => {
        if (data) setNotices(data);
      });
  };

  useEffect(() => {
    if (readFor.current !== me.role) loadMine(); // once read, a Tailscale flip must not undo what is half typed
    load();
  }, [me.role, me.away]);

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

  async function removeDevice(id: string, web = false) {
    // the last way to approve takes a second press
    if (isLastMethod(id, devices, passkeys) && lastOne !== id) return setLastOne(id);
    setLastOne(null);
    const params = { params: { path: { device_id: id } } };
    const client = api(me.role);
    const { response } = web ? await client.DELETE("/v1/passkeys/{device_id}", params) : await client.DELETE("/v1/devices/{device_id}", params);
    if (askedAgain(response, "settings", setNote)) return;
    if (response.ok) {
      setNote(web ? "Passkey removed." : "Device removed.");
      load();
    } else setNote(web ? "Could not remove passkey." : "Could not remove device.");
  }

  async function setNoticeChannel(kind: string, channel: Channel) {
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
      <div className="page-head">
        <div>
          <h1>Settings</h1>
          <p className="muted">These are yours only. YETI answers you in this style.</p>
        </div>
      </div>
      {note && <p role="status" className="notice">{note}</p>}
      <form className="card settings" onSubmit={(e) => void save(e)}>
        <h2>Personality</h2>
        <label className="setting">
          Style
          <select aria-label="Style" value={style} onChange={(e) => setStyle(e.target.value === "tired" ? "tired" : "composed")}>
            <option value="composed">Composed</option>
            <option value="tired">Tired</option>
          </select>
        </label>
        <label className="setting">
          Call me
          <input aria-label="Call me" value={address} maxLength={30} placeholder="your first name" onChange={(e) => setAddress(e.target.value)} />
        </label>
        <div className="acts"><button type="submit">Save</button></div>
      </form>
      {me.role !== "owner" && (
        <div className="card settings">
          <h2>Discord</h2>
          {linked ? (
            <div className="setting">
              Your Discord account is linked. <button onClick={() => void unlink()}>Unlink Discord</button>
            </div>
          ) : (
            <p className="muted">Not linked. Type /link in the house server to link your account.</p>
          )}
        </div>
      )}
      <div className="card settings">
        <h2>Voice</h2>
        <label className="setting">
          Tap to talk (click once to start, again to send)
          <input
            type="checkbox"
            checked={tap}
            onChange={(e) => {
              localStorage.setItem(TAP_KEY, e.target.checked ? "1" : "0");
              setTap(e.target.checked);
            }}
          />
        </label>
      </div>
      <div className="card settings">
        <h2>Devices &amp; passkeys</h2>
        <OnlyYours me={me} />
        {devices.length === 0 && <p className="muted">No phones registered for approvals yet.</p>}
        {devices.map((d) => (
          <div key={d.id} className="setting">
            <div>
              <strong>{PHONE[d.platform]}</strong> ({d.yours ? "Your phone" : d.person}){" "}
              <span className="muted">· {d.status === "pending" ? "Waiting for approval from your web app" : "Active"}</span>
            </div>
            <button onClick={() => void removeDevice(d.id)} aria-label={`Remove device ${d.id}`}>{lastOne === d.id ? "Remove anyway" : "Remove"}</button>
          </div>
        ))}
        {passkeys.map((k) => (
          <div key={k.id} className="setting">
            <div>
              <strong>Browser passkey</strong>{" "}
              <span className="muted">· added {new Date(k.created_at).toLocaleDateString("en-IE", { timeZone: "Europe/Dublin" })}{k.status === "pending" ? " · Waiting for approval" : ""}</span>
            </div>
            <button onClick={() => void removeDevice(k.id, true)} aria-label={`Remove passkey ${k.id}`}>{lastOne === k.id ? "Remove anyway" : "Remove passkey"}</button>
          </div>
        ))}
        {lastOne && <p role="alert">{LAST_METHOD}</p>}
      </div>
      <div className="card settings">
        <h2>Notifications</h2>
        <p className="muted">Choose which channel YETI uses for each notice.</p>
        {notices.map((n) => (
          <label key={n.kind} className="setting">
            {noticeName(n.kind)}
            <select aria-label={`${noticeName(n.kind)} channel`} value={n.channel} onChange={(e) => void setNoticeChannel(n.kind, e.target.value === "discord" ? "discord" : e.target.value === "both" ? "both" : "phone")}>
              {(["phone", "discord", "both"] as const).map((c) => (
                <option key={c} value={c}>{CHANNEL[c]}</option>
              ))}
            </select>
          </label>
        ))}
        <div className="acts"><button type="button" onClick={() => void sendTestNotice()}>Send test notice</button></div>
      </div>
      <Location me={me} />
      <Calendars me={me} />
      <Mornings me={me} />
    </section>
  );
}

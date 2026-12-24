// The phone's Settings rows that the web has too, on the same routes: the morning routines, Google
// Calendar and who sees where you are. Each row is the person's own say. Nothing here is new to core.
import * as Linking from "expo-linking";
import * as SecureStore from "expo-secure-store";
import { useCallback, useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import type { components, createApi } from "@yeti/api-client";

import { TAP_KEY } from "./talk";
import { Button, Section } from "./ui";
import { color, radius, space, ty } from "./theme";

type Api = ReturnType<typeof createApi>;
type Connection = components["schemas"]["ConnectionOut"];
const FAIL = "Something went wrong on the server. Please try again.";

const LABELS: Record<string, string> = {
  morning: "Morning brief and leave-by reminders",
  night_checkin: "Ask about tomorrow",
  evening_check: "Evening check (was it an office day)",
};

function Row({ label, on, onPress }: { label: string; on: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="switch" accessibilityState={{ checked: on }} accessibilityLabel={label} onPress={onPress} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", minHeight: 44, gap: space[3] }}>
      <Text style={[ty.body, { flex: 1 }]}>{label}</Text>
      <View style={{ width: 44, height: 26, borderRadius: radius.full, padding: 3, backgroundColor: on ? color.accent.primary : color.border.strong, alignItems: on ? "flex-end" : "flex-start" }}>
        <View style={{ width: 20, height: 20, borderRadius: radius.full, backgroundColor: color.surface.elevated }} />
      </View>
    </Pressable>
  );
}

export function TapToTalk() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    void SecureStore.getItemAsync(TAP_KEY).then((saved) => setOn(saved === "1"));
  }, []);
  return (
    <Section title="Voice">
      <Row
        label="Tap to talk (tap once to start, again to send)"
        on={on}
        onPress={() => {
          setOn(!on);
          void SecureStore.setItemAsync(TAP_KEY, on ? "0" : "1");
        }}
      />
    </Section>
  );
}

export function Mornings({ api, say }: { api: Api; say: (note: string) => void }) {
  const [rows, setRows] = useState<{ name: string; enabled: boolean }[]>([]);
  useEffect(() => {
    void api.GET("/v1/routines").then(({ data }) => (data ? setRows(data) : say(FAIL)), () => {});
  }, [api, say]);
  async function toggle(name: string, enabled: boolean) {
    const { data } = await api.PATCH("/v1/routines/{name}", { params: { path: { name } }, body: { enabled: !enabled } });
    if (!data) return say("That didn't save. Please try again.");
    setRows((all) => all.map((r) => (r.name === name ? data : r)));
  }
  if (rows.length === 0) return null;
  return (
    <Section title="Mornings">
      {rows.map((r) => (
        <Row key={r.name} label={LABELS[r.name] ?? r.name} on={r.enabled} onPress={() => void toggle(r.name, r.enabled)} />
      ))}
    </Section>
  );
}

export function Calendars({ api, say }: { api: Api; say: (note: string) => void }) {
  const [state, setState] = useState<Connection | null>(null);
  useEffect(() => {
    void api.GET("/v1/connect/google").then(({ data }) => setState(data ?? null), () => {});
  }, [api]);
  async function connect() {
    const { data } = await api.GET("/v1/connect/google/start");
    if (!data) return say(FAIL);
    void Linking.openURL(data.url);
  }
  async function disconnect() {
    const { response } = await api.DELETE("/v1/connect/google");
    if (!response.ok) return say("Google couldn't be reached to disconnect. Nothing was changed. Try again.");
    setState((s) => (s ? { ...s, connected: false, needs_reconnect: false, calendars: [] } : s));
    say("Disconnected.");
  }
  async function tick(id: string, ticked: boolean) {
    const ids = (state?.calendars ?? []).filter((c) => (c.id === id ? ticked : c.ticked)).map((c) => c.id);
    const { data } = await api.PATCH("/v1/connect/google/calendars", { body: { ids } });
    if (!data) return say("That didn't save. Please try again.");
    setState((s) => (s ? { ...s, calendars: data } : s));
  }
  if (!state?.configured) return null; // not set up on this server: nothing to offer
  return (
    <Section title="Calendar">
      {state.needs_reconnect && <Text accessibilityRole="alert" style={ty.small}>Google Calendar needs reconnecting.</Text>}
      {state.connected ? (
        <>
          {state.calendars.map((c) => (
            <Row key={c.id} label={c.summary} on={c.ticked} onPress={() => void tick(c.id, !c.ticked)} />
          ))}
          <Button title="Disconnect Google" tone="danger" onPress={() => void disconnect()} />
        </>
      ) : (
        <Button title={state.needs_reconnect ? "Reconnect Google" : "Connect Google"} tone="secondary" onPress={() => void connect()} />
      )}
    </Section>
  );
}

export function LocationSharing({ api, say }: { api: Api; say: (note: string) => void }) {
  const [shares, setShares] = useState<{ shared_with: { viewer_id: string; viewer_name: string }[]; could_share_with: { id: string; display_name: string }[] } | null>(null);
  const load = useCallback(async () => {
    const { data } = await api.GET("/v1/location/shares");
    if (data) setShares(data);
  }, [api]);
  useEffect(() => void load(), [load]);
  async function share(viewer_id: string) {
    const { data } = await api.POST("/v1/location/shares", { body: { viewer_id } });
    say(data ? "Shared." : FAIL);
    void load();
  }
  async function stop(viewer_id: string) {
    const { response } = await api.DELETE("/v1/location/shares/{viewer_id}", { params: { path: { viewer_id } } });
    say(response.ok ? "Stopped. They can't see it now." : FAIL);
    void load();
  }
  if (!shares) return null;
  return (
    <Section title="Location sharing">
      <Text style={ty.muted}>Only you decide who sees where you are. Each person is one direction.</Text>
      {shares.shared_with.map((s) => (
        <View key={s.viewer_id} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={ty.body}>{s.viewer_name}</Text>
          <Button title="Stop" tone="danger" onPress={() => void stop(s.viewer_id)} />
        </View>
      ))}
      {shares.could_share_with.map((c) => (
        <View key={c.id} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
          <Text style={ty.body}>{c.display_name}</Text>
          <Button title="Share" tone="secondary" onPress={() => void share(c.id)} />
        </View>
      ))}
    </Section>
  );
}

import { Redirect, useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { useCallback, useEffect, useState } from "react";
import { RefreshControl, ScrollView, Text, View } from "react-native";
import type { components } from "@yeti/api-client";
import { backupLine, timetableAge, timetableState } from "@yeti/api-client";

import { AwayScreen, useAway } from "./Away";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button, IconButton, Screen } from "./ui";

// Services, System and Usage: Arnav's, read only. Core answers anyone else as if they didn't exist.

type Row = components["schemas"]["ServiceRow"];
type Client = ReturnType<typeof useSession>["api"];
const STATE: Record<string, string> = { fake: "Made-up data", live: "Connected", "live (read-only)": "Connected, read-only", "off (no credential)": "Not set up", "off (unreachable)": "Unreachable" };
const card = { gap: space[3], backgroundColor: color.surface.card, borderRadius: radius.card, padding: space[4] };

function Page<T>({ title, sub, read, children }: { title: string; sub: string; read: (api: Client) => Promise<{ data?: T }>; children: (data: T, reload: (quietly?: boolean) => Promise<void>) => React.ReactNode }) {
  const { api, me } = useSession();
  const router = useRouter();
  const [data, setData] = useState<T | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const owner = me?.role === "owner";
  const away = useAway();

  // quietly: a poll, which must not flash the pull-to-refresh spinner
  const load = useCallback(async (quietly?: boolean) => {
    if (!quietly) setBusy(true);
    try {
      const got = await read(api);
      if (got.data) setData(got.data);
      setNote(got.data ? null : "I couldn't read that from YETI.");
    } catch {
      setNote("I can't reach YETI right now.");
    } finally {
      setBusy(false);
    }
  }, [api, read]);
  useEffect(() => {
    if (owner && !away) void load();
  }, [owner, away, load]);

  if (!owner) return <Redirect href="/chat" />;
  if (away) return <AwayScreen />;
  return (
    <Screen>
      <View style={{ flexDirection: "row", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
      </View>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }} refreshControl={<RefreshControl refreshing={busy} onRefresh={() => void load()} tintColor={color.accent.primary} />}>
        <View style={{ gap: space[1] }}>
          <Text style={ty.h1} accessibilityRole="header">{title}</Text>
          <Text style={ty.muted}>{sub}</Text>
        </View>
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
        {data && children(data, load)}
      </ScrollView>
    </Screen>
  );
}

function Line({ name, detail, value, warn }: { name: string; detail?: string | null; value?: string; warn?: boolean }) {
  return (
    <View accessible accessibilityLabel={value ? `${name}: ${value}` : name} style={{ flexDirection: "row", alignItems: "center", gap: space[3], minHeight: 44 }}>
      <View style={{ flex: 1 }}>
        <Text style={ty.bodyMedium}>{name}</Text>
        {!!detail && <Text style={ty.caption}>{detail}</Text>}
      </View>
      {!!value && <Text style={[ty.small, warn ? { color: color.state.warning } : undefined]}>{value}</Text>}
    </View>
  );
}

const connectors = (rows: Row[]) => rows.map((r) => <Line key={r.name} name={r.name} detail={r.host} value={STATE[r.state] ?? r.state} warn={r.state.startsWith("off")} />);

export function Services() {
  const { api } = useSession();
  const [failed, setFailed] = useState(false);
  const check = async (reload: () => unknown) => {
    const done = await api.POST("/v1/admin/credentials/reload").then((r) => !!r.data, () => false);
    await reload();
    setFailed(!done);
  };
  return (
    <Page title="Services" sub="Apps on your boxes that YETI can use. Keys live in your Vaultwarden YETI collection." read={useCallback((c: Client) => c.GET("/v1/services"), [])}>
      {(data, reload) => (
        <>
          <View style={card}>
            <Text style={ty.h3} accessibilityRole="header">Found, not connected</Text>
            {data.demo && <Text style={ty.caption}>(demo data)</Text>}
            {!data.scan_available && <Text style={ty.muted}>Scanning the boxes isn’t available yet.</Text>}
            {data.found.map((f) => <Line key={f.name} name={f.name} detail={`${f.box} · port ${f.port}`} />)}
          </View>
          <View style={card}>{connectors(data.connectors)}</View>
          {/* keys are in Vaultwarden: checking again re-reads them and probes each service */}
          {failed && <Text accessibilityRole="alert" style={ty.small}>Check again didn’t work. What you see is from before.</Text>}
          <Button title="Check again" tone="secondary" onPress={() => void check(reload)} />
        </>
      )}
    </Page>
  );
}

function TimetableCard({ t, reload }: { t: components["schemas"]["System"]["timetable"]; reload: (quietly?: boolean) => Promise<void> }) {
  const { api } = useSession();
  const [failed, setFailed] = useState(false);
  const checking = !!t?.checking;
  useEffect(() => {
    if (!checking) return;
    const poll = setInterval(() => void reload(true), 2000);
    return () => clearInterval(poll);
  }, [checking, reload]);
  const refresh = async () => {
    const started = await api.POST("/v1/system/timetable/refresh").then((r) => !!r.data, () => false);
    setFailed(!started);
    await reload(true);
  };
  return (
    <View style={card}>
      <Text style={ty.h3} accessibilityRole="header">Bus and Luas timetable</Text>
      <Text style={ty.caption}>{timetableAge(t)}</Text>
      <Text accessibilityLiveRegion="polite" style={[ty.small, t?.result === "failed" && !checking ? { color: color.state.warning } : undefined]}>{timetableState(t)}</Text>
      {failed && <Text accessibilityRole="alert" style={ty.small}>The check didn’t start.</Text>}
      {t?.mode === "live" && <Button title="Refresh timetable" tone="secondary" disabled={checking} onPress={() => void refresh()} />}
    </View>
  );
}

export function System() {
  return (
    <Page title="System" sub="What YETI itself depends on. Upgrades and restarts stay in the terminal." read={useCallback((c: Client) => c.GET("/v1/system"), [])}>
      {(data, reload) => (
        <>
          <View style={card}>{data.checks.map((c) => <Line key={c.name} name={c.name} value={c.up ? "Up" : "Down"} warn={!c.up} />)}</View>
          <View style={card}>
            <Line name="Last backup" value={backupLine(data.backup)} warn={data.backup?.ok === false} />
          </View>
          <TimetableCard t={data.timetable} reload={reload} />
          <View style={card}>
            <Text style={ty.h3} accessibilityRole="header">Connectors</Text>
            {connectors(data.connectors)}
          </View>
        </>
      )}
    </Page>
  );
}

// the gateway keeps one running total per key, not a figure for the month
const SPEND_NOTE = "YETI’s key, since its budget was last reset. Not only this month.";
const money = (v: number) => `$${v.toFixed(2)}`; // LiteLLM counts in US dollars

export function Usage() {
  return (
    <Page title="Usage" sub="Counts for this month, never what was said." read={useCallback((c: Client) => c.GET("/v1/usage"), [])}>
      {(data) => (
        <>
          <View style={card}>
            <Text style={ty.caption}>LITELLM SPEND</Text>
            <Text style={ty.h2}>{data.spend_usd == null ? "Not available" : money(data.spend_usd)}</Text>
            {data.budget_usd != null && <Text style={ty.muted}>of {money(data.budget_usd)}</Text>}
            <Text style={ty.muted}>{SPEND_NOTE}</Text>
          </View>
          <View style={card}>
            <Text style={ty.caption}>REQUESTS THIS MONTH</Text>
            <Text style={ty.h2}>{data.turns}</Text>
            <Text style={ty.muted}>{data.private_turns} private, kept in the house</Text>
          </View>
          <View style={card}>
            <Text style={ty.h3} accessibilityRole="header">By role</Text>
            {data.roles.length === 0 && <Text style={ty.muted}>Nothing yet this month.</Text>}
            {data.roles.map((r) => <Line key={r.role} name={r.role} value={String(r.turns)} />)}
          </View>
        </>
      )}
    </Page>
  );
}

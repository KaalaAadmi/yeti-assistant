import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { ChevronLeft, Plus } from "lucide-react-native";
import { useCallback, useState } from "react";
import { Pressable, ScrollView, Switch, Text, View } from "react-native";
import type { HomeRoutines } from "@yeti/api-client";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

export default function Routines() {
  const { api } = useSession();
  const router = useRouter();
  const { note: told } = useLocalSearchParams<{ note?: string }>();
  const [listing, setListing] = useState<HomeRoutines | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api.GET("/v1/home/routines");
      if (data) setListing(data);
      else setNote("I couldn't load the routines right now.");
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    }
  }, [api]);

  useFocusEffect(useCallback(() => void load(), [load]));

  async function toggle(id: string, enabled: boolean) {
    setNote(null);
    try {
      const { response } = await api.PATCH("/v1/home/routines/{routine_id}", { params: { path: { routine_id: id } }, body: { enabled } });
      if (!response.ok) setNote("That didn't work.");
      await load();
    } catch {
      setNote("Could not reach the server.");
    }
  }

  const edit = (params: { id?: string }) => router.push({ pathname: "/routine", params: { ...params, t: String(Date.now()) } });
  const shown = note ?? told;

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Home" onPress={() => router.navigate("/home")} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center" }]} accessibilityRole="header">
          Routines
        </Text>
        <IconButton icon={Plus} label="New routine" tint={color.accent.text} onPress={() => edit({})} />
      </View>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[3] }}>
        <Text style={ty.muted}>Things YETI does on its own, when you said so.</Text>
        {shown && <Text accessibilityRole="alert" style={ty.small}>{shown}</Text>}
        {listing?.routines.length === 0 && <Text style={ty.muted}>No routines yet.</Text>}
        {listing?.routines.map((r) => (
          <View key={r.id} style={{ flexDirection: "row", alignItems: "center", gap: space[3], backgroundColor: color.surface.card, borderRadius: radius.card, padding: space[3] }}>
            <Pressable accessibilityRole="button" accessibilityLabel={`Edit ${r.definition.name}`} onPress={() => edit({ id: r.id })} style={{ flex: 1, gap: space[1], minHeight: 44 }}>
              <Text style={ty.bodyMedium}>{r.definition.name}</Text>
              <Text style={ty.muted}>{r.summary.slice(r.definition.name.length + 4)}</Text>
            </Pressable>
            <Switch
              accessibilityLabel={`${r.definition.name} on`}
              value={r.enabled}
              onValueChange={(v) => void toggle(r.id, v)}
              trackColor={{ false: color.bg.raised, true: color.accent.primary }}
              thumbColor={r.enabled ? color.text.onAccent : color.text.muted}
            />
          </View>
        ))}
        {listing?.waiting.map((w) => (
          <Text key={w.approval_id} style={ty.muted}>
            Waiting for approval until {new Date(w.expires_at).toLocaleTimeString("en-IE", { hour: "2-digit", minute: "2-digit" })}: {w.summary}
          </Text>
        ))}
        <Button title="New routine" tone="secondary" onPress={() => edit({})} accessibilityLabel="Make a new routine" />
        <Text style={ty.muted}>A routine that touches shared rooms needs approval first. Home Assistant&apos;s own automations keep working if YETI is down.</Text>
      </ScrollView>
    </Screen>
  );
}

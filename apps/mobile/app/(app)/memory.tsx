import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import { ChevronLeft, Trash2 } from "lucide-react-native";
import type { components } from "@yeti/api-client";

import { refused } from "../../src/refused";
import { useSession } from "../../src/session";
import { color, overlay, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type MemoryFact = components["schemas"]["MemoryOut"];
type Filter = "all" | "personal" | "private";

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "personal", label: "Personal" },
  { key: "private", label: "Private" },
];

/** "From 'Morning plans' · 3 Dec". A fact filed before core kept its source has no line. */
function sourceLine(f: MemoryFact): string | null {
  if (!f.source) return null;
  const day = f.source_at
    ? new Date(`${f.source_at}T12:00:00`).toLocaleDateString("en-IE", { day: "numeric", month: "short" })
    : null;
  return `From “${f.source}”${day ? ` · ${day}` : ""}`;
}

export default function Memory() {
  const { api } = useSession();
  const router = useRouter();
  const [facts, setFacts] = useState<MemoryFact[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");
  const [forgetTarget, setForgetTarget] = useState<MemoryFact | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/memories");
      if (res.data) {
        setFacts(res.data);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const confirmForget = async () => {
    if (!forgetTarget) return;
    const target = forgetTarget;
    setForgetTarget(null);
    setNote(await refused(api.DELETE("/v1/memories/{memory_id}", { params: { path: { memory_id: target.id } } }), "Could not forget memory."));
    void load();
  };

  const count = (k: Filter) => (k === "all" ? facts.length : facts.filter((f) => f.data_class === k).length);
  const shown = filter === "all" ? facts : facts.filter((f) => f.data_class === filter);

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Memory
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <View style={{ gap: space[1] }}>
          <Text style={ty.h1} accessibilityRole="header">Memory</Text>
          <Text style={ty.muted}>Only you can see this page. Forgetting is permanent.</Text>
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        <View
          accessibilityRole="radiogroup"
          style={{
            flexDirection: "row",
            gap: 4,
            padding: 4,
            borderRadius: radius.button,
            backgroundColor: color.bg.raised,
            borderWidth: 1,
            borderColor: color.border.subtle,
          }}
        >
          {FILTERS.map(({ key, label }) => {
            const selected = filter === key;
            return (
              <Pressable
                key={key}
                accessibilityRole="radio"
                accessibilityLabel={`${label}, ${count(key)}`}
                accessibilityState={{ selected, checked: selected }}
                onPress={() => setFilter(key)}
                style={{
                  flex: 1,
                  minHeight: 36,
                  alignItems: "center",
                  justifyContent: "center",
                  borderRadius: radius.sm,
                  backgroundColor: selected ? color.surface.card : "transparent",
                }}
              >
                <Text style={[ty.bodyMedium, { color: selected ? color.text.primary : color.text.muted }]}>
                  {label} · {count(key)}
                </Text>
              </Pressable>
            );
          })}
        </View>

        {loading && facts.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : shown.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No facts in memory.</Text>
        ) : (
          <View style={{ gap: space[2] }}>
            {shown.map((f) => (
              <View
                key={f.id}
                testID={`memory-${f.data_class}`}
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  gap: space[3],
                  backgroundColor: f.data_class === "private" ? color.state.privateSubtle : color.surface.card,
                  borderRadius: radius.card,
                  borderWidth: 1,
                  borderColor: f.data_class === "private" ? color.state.private : color.surface.card,
                  paddingVertical: space[3],
                  paddingHorizontal: space[4],
                }}
              >
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={ty.bodyMedium}>{f.text}</Text>
                  {sourceLine(f) && <Text style={ty.muted}>{sourceLine(f)}</Text>}
                </View>
                <Button
                  title="Forget"
                  accessibilityLabel={`Forget ${f.text}`}
                  tone="ghost"
                  style={{ minHeight: 36, paddingHorizontal: space[3] }}
                  onPress={() => setForgetTarget(f)}
                />
              </View>
            ))}
          </View>
        )}
      </ScrollView>

      {/* Confirmation Modal */}
      <Modal visible={!!forgetTarget} transparent animationType="fade">
        <View style={{ flex: 1, backgroundColor: overlay.scrim, justifyContent: "flex-end", padding: space[4] }}>
          <View
            style={{
              backgroundColor: color.surface.card,
              borderRadius: radius.card,
              padding: space[5],
              gap: space[3],
              borderWidth: 1,
              borderColor: color.border.strong,
            }}
          >
            <Text style={[ty.h2, { textAlign: "center" }]}>Forget this?</Text>
            <Text style={[ty.body, { textAlign: "center", color: color.text.secondary }]}>
              “{forgetTarget?.text}” will be deleted and can’t be brought back.
            </Text>
            <View style={{ gap: space[2], marginTop: space[2] }}>
              <Button title="Forget" accessibilityLabel="Confirm forget" tone="danger" onPress={() => void confirmForget()} />
              <Button title="Cancel" tone="secondary" onPress={() => setForgetTarget(null)} />
            </View>
          </View>
        </View>
      </Modal>
    </Screen>
  );
}

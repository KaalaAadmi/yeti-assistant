import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Modal,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import { ChevronLeft, Trash2 } from "lucide-react-native";
import type { components } from "@yeti/api-client";

import { useSession } from "../../src/session";
import { color, overlay, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type MemoryFact = components["schemas"]["MemoryOut"];

export default function Memory() {
  const { api } = useSession();
  const router = useRouter();
  const [facts, setFacts] = useState<MemoryFact[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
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

  useEffect(() => {
    void load();
  }, [load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const confirmForget = async () => {
    if (!forgetTarget) return;
    const target = forgetTarget;
    setForgetTarget(null);
    try {
      await api.DELETE("/v1/memories/{memory_id}", {
        params: { path: { memory_id: target.id } },
      });
      void load();
    } catch {
      setNote("Could not forget memory.");
    }
  };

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

        {loading && facts.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : facts.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No facts in memory.</Text>
        ) : (
          <View style={{ gap: space[2] }}>
            {facts.map((f) => (
              <View
                key={f.id}
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  gap: space[3],
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  padding: space[4],
                }}
              >
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={ty.bodyMedium}>{f.text}</Text>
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

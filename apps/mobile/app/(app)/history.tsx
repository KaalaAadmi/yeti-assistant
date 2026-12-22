import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import { ChevronLeft, Lock } from "lucide-react-native";
import type { components } from "@yeti/api-client";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { IconButton, Screen } from "../../src/ui";

type ToolCall = {
  tool: string;
  server: string;
  result: string;
  output_summary?: string | null;
  risk: string;
};

type HistoryItem = components["schemas"]["HistoryEntry"];

export default function History() {
  const { api } = useSession();
  const router = useRouter();
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [filter, setFilter] = useState<"all" | "actions" | "approvals" | "failed">("all");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/history");
      if (res.data) {
        setItems(res.data);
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

  const failedOf = (item: HistoryItem) =>
    item.status === "failed" || item.status === "rejected" || item.status === "error" || item.tool_calls?.some((t) => t.result === "error" || t.result === "failed");
  const needsApproval = (item: HistoryItem) => item.tool_calls?.some((t) => t.approval_id);
  const stateOf = (item: HistoryItem) => {
    if (failedOf(item)) return { label: "Failed", tint: color.state.danger };
    if (item.tool_calls?.some((t) => t.approval_status === "pending")) return { label: "Waiting", tint: color.state.warning };
    if (item.data_class === "private") return { label: "Private", tint: color.state.private };
    return { label: "Done", tint: color.state.success };
  };

  const filtered = items.filter((item) => {
    if (filter === "actions") return item.tool_calls && item.tool_calls.length > 0;
    if (filter === "approvals") return needsApproval(item);
    if (filter === "failed") return failedOf(item);
    return true;
  });

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          History
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <Text style={ty.h1} accessibilityRole="header">History</Text>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {/* Filter Radios */}
        <View
          style={{
            flexDirection: "row",
            backgroundColor: color.bg.raised,
            borderRadius: radius.button,
            padding: 3,
            gap: 4,
          }}
        >
          {(
            [
              { key: "all", label: "All" },
              { key: "actions", label: "Actions" },
              { key: "approvals", label: "Approvals" },
              { key: "failed", label: "Failed" },
            ] as const
          ).map((tab) => {
            const selected = filter === tab.key;
            return (
              <Pressable
                key={tab.key}
                accessibilityRole="button"
                accessibilityLabel={tab.label}
                accessibilityState={{ selected }}
                onPress={() => setFilter(tab.key)}
                style={{
                  flex: 1,
                  minHeight: 36,
                  alignItems: "center",
                  justifyContent: "center",
                  borderRadius: radius.sm,
                  backgroundColor: selected ? color.surface.card : "transparent",
                }}
              >
                <Text style={[ty.caption, { color: selected ? color.text.primary : color.text.muted }]}>
                  {tab.label}
                </Text>
              </Pressable>
            );
          })}
        </View>

        {loading && items.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : filtered.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No history records.</Text>
        ) : (
          <View style={{ gap: space[2] }}>
            {filtered.map((item) => {
              const label = item.input_text;
              let time = "";
              const d = new Date(item.created_at);
              time = isNaN(d.getTime()) ? item.created_at : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
              const tool = item.tool_calls?.[0];
              const state = stateOf(item);

              return (
                <View
                  key={item.id}
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space[3],
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    padding: space[4],
                  }}
                >
                  {time ? <Text style={[ty.code, { color: color.text.muted }]}>{time}</Text> : null}
                  <View
                    style={{
                      width: 10,
                      height: 10,
                      borderRadius: radius.full,
                      backgroundColor: state.tint,
                    }}
                  />
                  <View style={{ flex: 1, gap: 2 }}>
                    {item.masked ? (
                      <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
                        <Lock size={14} color={color.state.private} />
                        <Text style={[ty.bodyMedium, { color: color.state.private }]}>{label}</Text>
                      </View>
                    ) : (
                      <Text style={ty.bodyMedium}>{label}</Text>
                    )}
                    {item.masked && <Text style={ty.caption}>{item.user_name}</Text>}
                    {tool?.output_summary && <Text style={ty.caption}>{tool.output_summary}</Text>}
                  </View>
                  <Text style={[ty.caption, { color: state.tint }]}>{state.label}</Text>
                </View>
              );
            })}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}

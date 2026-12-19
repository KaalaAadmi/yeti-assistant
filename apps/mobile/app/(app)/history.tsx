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
import { ChevronLeft } from "lucide-react-native";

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

type HistoryItem = {
  id: string;
  input_text?: string;
  text?: string;
  summary?: string;
  action?: string;
  reply_text?: string | null;
  created_at?: string;
  timestamp?: string;
  status?: string;
  tool_calls?: ToolCall[];
};

export default function History() {
  const { api } = useSession();
  const router = useRouter();
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [filter, setFilter] = useState<"all" | "actions" | "failed">("all");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/history");
      if (res.data) {
        setItems(res.data as unknown as HistoryItem[]);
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

  const filtered = items.filter((item) => {
    const hasTools = item.tool_calls && item.tool_calls.length > 0;
    const isFailed = item.status === "failed" || item.status === "rejected" || item.status === "error" || item.tool_calls?.some((t) => t.result === "error" || t.result === "failed");
    if (filter === "actions") return hasTools;
    if (filter === "failed") return isFailed;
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
              const label = item.input_text || item.text || item.summary || item.action || "";
              let time = "";
              if (item.created_at) {
                const d = new Date(item.created_at);
                time = isNaN(d.getTime()) ? item.created_at : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
              } else if (item.timestamp) {
                time = item.timestamp;
              }
              const tool = item.tool_calls?.[0];
              const isFailed = item.status === "failed" || item.status === "rejected" || item.status === "error" || item.tool_calls?.some((t) => t.result === "error" || t.result === "failed");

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
                      backgroundColor: isFailed ? color.state.danger : color.state.success,
                    }}
                  />
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={ty.bodyMedium}>{label}</Text>
                    {tool?.output_summary && <Text style={ty.caption}>{tool.output_summary}</Text>}
                  </View>
                  <Text style={[ty.caption, { color: isFailed ? color.state.danger : color.state.success }]}>
                    {isFailed ? "Failed" : "Done"}
                  </Text>
                </View>
              );
            })}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}

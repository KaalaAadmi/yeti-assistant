import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import { Check, ChevronLeft, Cpu, Link } from "lucide-react-native";
import type { components } from "@yeti/api-client";

import { AwayScreen, useAway } from "../../src/Away";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { IconButton, Screen } from "../../src/ui";

type Connector = components["schemas"]["ConnectorState"];

export default function Connectors() {
  const { api, me } = useSession();
  const router = useRouter();
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";
  const away = useAway();

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/health/connectors");
      if (res.data) {
        setConnectors(res.data);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  // a hidden tab stays mounted: read again each time it is opened
  useFocusEffect(
    useCallback(() => {
    if (isOwner && !away) {
      void load();
    } else {
      setLoading(false);
    }
  }, [isOwner, away, load]),
  );

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  if (away) return <AwayScreen />;

  if (!isOwner) {
    return (
      <Screen>
        <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
          <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
          <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">Connectors</Text>
        </View>
        <View style={{ padding: space[5], gap: space[3], alignItems: "center" }}>
          <Text style={ty.body}>Only the house owner can inspect connectors.</Text>
        </View>
      </Screen>
    );
  }

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Connectors
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <View style={{ gap: space[1] }}>
          <Text style={ty.h1} accessibilityRole="header">Connectors</Text>
          <Text style={ty.muted}>Status of external integrations.</Text>
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading && connectors.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : connectors.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[6] }]}>No connectors configured.</Text>
        ) : (
          <View style={{ gap: space[2] }}>
            {connectors.map((c) => {
              // Core's states: live, live (read-only), fake, off (no credential), off (unreachable).
              const isConnected = c.state.startsWith("live");
              const isError = c.state === "off (unreachable)";
              const status = isConnected ? "Connected" : isError ? "Error" : c.state === "fake" ? "Demo data" : "Off";
              const details = c.state === "live (read-only)" ? "Read-only" : isError ? "Unreachable" : c.host;
              return (
                <View
                  key={c.name}
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space[3],
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    padding: space[4],
                  }}
                >
                  <Cpu size={22} color={color.text.secondary} strokeWidth={1.75} />
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={ty.bodyMedium}>{c.name}</Text>
                    {details && <Text style={[ty.caption, isError ? { color: color.state.danger } : undefined]}>{details}</Text>}
                  </View>
                  <View
                    style={{
                      paddingHorizontal: space[3],
                      paddingVertical: 3,
                      borderRadius: radius.full,
                      backgroundColor: isConnected ? color.state.successSubtle : isError ? color.state.dangerSubtle : color.bg.raised,
                    }}
                  >
                    <Text style={[ty.caption, { color: isConnected ? color.state.success : isError ? color.state.danger : color.text.muted }]}>
                      {status}
                    </Text>
                  </View>
                </View>
              );
            })}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}

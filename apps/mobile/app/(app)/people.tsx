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
import { ChevronLeft, ChevronRight, User } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { IconButton, Screen } from "../../src/ui";

type Person = {
  id: string;
  display_name: string;
  role: "owner" | "partner" | "flatmate" | "guest";
  devices?: { id: string; platform: string }[];
  discord_user?: string | null;
  grants?: string[];
};

export default function People() {
  const { api, me } = useSession();
  const router = useRouter();
  const [people, setPeople] = useState<Person[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/people");
      if (res.data) {
        setPeople(res.data as unknown as Person[]);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useEffect(() => {
    if (isOwner) {
      void load();
    } else {
      setLoading(false);
    }
  }, [isOwner, load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  if (!isOwner) {
    return (
      <Screen>
        <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
          <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
          <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">People</Text>
        </View>
        <View style={{ padding: space[5], gap: space[3], alignItems: "center" }}>
          <Text style={ty.body}>Only the house owner can manage people.</Text>
        </View>
      </Screen>
    );
  }

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          People
        </Text>
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <View style={{ gap: space[1] }}>
          <Text style={ty.h1} accessibilityRole="header">People</Text>
          <Text style={ty.muted}>Who lives here and what they can use.</Text>
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading && people.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : (
          <View style={{ gap: space[2] }}>
            {people.map((p) => {
              const initial = p.display_name ? p.display_name[0].toUpperCase() : "?";
              const roleTitle = p.role.charAt(0).toUpperCase() + p.role.slice(1);
              const deviceSummary = p.devices && p.devices.length > 0
                ? p.devices.map((d) => d.platform).join(" · ")
                : p.discord_user ? `${p.discord_user} on Discord` : "No registered devices";

              return (
                <Pressable
                  key={p.id}
                  accessibilityRole="button"
                  accessibilityLabel={`${p.display_name}, ${p.role}`}
                  onPress={() => router.push(`/person-detail?id=${p.id}` as never)}
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space[3],
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    padding: space[4],
                  }}
                >
                  <View
                    style={{
                      width: 40,
                      height: 40,
                      borderRadius: radius.full,
                      backgroundColor: color.bg.raised,
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <Text style={[ty.bodyMedium, { color: color.accent.text }]}>{initial}</Text>
                  </View>
                  <View style={{ flex: 1, gap: 2 }}>
                    <Text style={ty.bodyMedium}>{p.display_name}</Text>
                    <Text style={ty.caption}>{deviceSummary}</Text>
                  </View>
                  <View
                    style={{
                      paddingHorizontal: space[3],
                      paddingVertical: 3,
                      borderRadius: radius.full,
                      backgroundColor: p.role === "owner" ? color.bg.raised : color.bg.raised,
                    }}
                  >
                    <Text style={[ty.caption, { color: p.role === "owner" ? color.accent.text : color.text.muted }]}>
                      {roleTitle}
                    </Text>
                  </View>
                  <ChevronRight size={18} color={color.text.muted} strokeWidth={1.75} />
                </Pressable>
              );
            })}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}

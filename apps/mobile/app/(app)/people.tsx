import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import type { components } from "@yeti/api-client";
import { ChevronLeft, ChevronRight } from "lucide-react-native";

import { Invites } from "../../src/Invites";
import { refused } from "../../src/refused";
import { AwayScreen, useAway } from "../../src/Away";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Person = components["schemas"]["PersonOut"];
type Phone = components["schemas"]["PhoneOut"];
type Block = components["schemas"]["DiscordBlock"];
type Removed = components["schemas"]["RemovedPerson"];

/** "iPhone · Android phone", or "Web only" when they have no phone with a key. */
function phonesLine(phones: Phone[]): string {
  if (phones.length === 0) return "Web only";
  return phones.map((p) => (p.platform === "ios" ? "iPhone" : "Android phone")).join(" · ");
}

/** The line under a name: their phones, then their Discord account. */
function accountLine(p: Person, phones: Phone[]): string {
  if (p.role === "guest") return phones.length ? phonesLine(phones) : "Web only";
  const discord = p.discord_name ? `${p.discord_name} on Discord` : p.discord_linked ? "Discord linked" : null;
  return [phonesLine(phones), discord].filter(Boolean).join(" · ");
}

export default function People() {
  const { api, me } = useSession();
  const router = useRouter();
  const [people, setPeople] = useState<Person[]>([]);
  const [phones, setPhones] = useState<Record<string, Phone[]>>({});
  const [blocked, setBlocked] = useState<Block[]>([]);
  const [removed, setRemoved] = useState<Removed[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [pulls, setPulls] = useState(0);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";
  const away = useAway();

  const load = useCallback(async () => {
    try {
      const [res, blocks, gone] = await Promise.all([
        api.GET("/v1/people"),
        api.GET("/v1/people/discord-blocks"),
        api.GET("/v1/people/removed"),
      ]);
      if (gone.data) setRemoved(gone.data);
      if (res.data) {
        setPeople(res.data);
        const lists = await Promise.all(
          res.data.map((p) => api.GET("/v1/devices", { params: { query: { person: p.id } } })),
        );
        setPhones(Object.fromEntries(res.data.map((p, i) => [p.id, lists[i].data ?? []])));
      }
      if (blocks.data) setBlocked(blocks.data);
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

  const allow = async (b: Block) => {
    const problem = await refused(api.DELETE("/v1/people/discord-blocks/{discord_id}", { params: { path: { discord_id: b.discord_id } } }), "Could not allow that account.");
    if (problem) return setNote(problem);
    setBlocked((prev) => prev.filter((x) => x.discord_id !== b.discord_id));
  };

  const undo = async (p: Removed) => {
    try {
      const { data } = await api.POST("/v1/people/{person_id}/restore", { params: { path: { person_id: p.id } } });
      setNote(data ? `Approve undoing ${p.display_name}'s removal in Approvals.` : "I couldn't ask to undo that.");
    } catch {
      setNote("I couldn't ask to undo that.");
    }
  };

  const onRefresh = () => {
    setRefreshing(true);
    setPulls((n) => n + 1);
    void load();
  };

  if (away) return <AwayScreen />;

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
              const accountSummary = accountLine(p, phones[p.id] ?? []);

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
                    <Text style={ty.caption}>{accountSummary}</Text>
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

        <Invites refresh={pulls} />

        {removed.length > 0 && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.caption} accessibilityRole="header">BEING REMOVED</Text>
            {removed.map((r) => (
              <View
                key={r.id}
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
                  <Text style={ty.bodyMedium}>{r.display_name}</Text>
                  <Text style={ty.caption}>{`Data deleted ${new Date(r.deletes_at).toLocaleDateString("en-IE", { day: "numeric", month: "long" })}`}</Text>
                </View>
                <Button
                  title="Undo"
                  accessibilityLabel={`Undo removing ${r.display_name}`}
                  tone="ghost"
                  style={{ minHeight: 44, paddingHorizontal: space[3] }}
                  onPress={() => void undo(r)}
                />
              </View>
            ))}
          </View>
        )}

        {blocked.length > 0 && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.caption} accessibilityRole="header">BLOCKED</Text>
            {blocked.map((b) => (
              <View
                key={b.discord_id}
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
                    backgroundColor: color.state.dangerSubtle,
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <Text style={[ty.bodyMedium, { color: color.state.danger }]}>?</Text>
                </View>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={ty.code}>{b.discord_name}</Text>
                  <Text style={ty.caption}>Declined {b.rejections} times · can’t ask to link</Text>
                </View>
                <Button
                  title="Allow"
                  accessibilityLabel={`Allow ${b.discord_name}`}
                  tone="ghost"
                  style={{ minHeight: 36, paddingHorizontal: space[3] }}
                  onPress={() => void allow(b)}
                />
              </View>
            ))}
          </View>
        )}
      </ScrollView>
    </Screen>
  );
}

import { useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  Text,
  View,
} from "react-native";
import { ChevronLeft, Trash2, User } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, overlay, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen, Section } from "../../src/ui";

type Person = {
  id: string;
  display_name: string;
  role: "owner" | "partner" | "flatmate" | "guest";
  devices?: { id: string; platform: string; last_seen?: string }[];
  discord_user?: string | null;
  grants?: string[];
  created_at?: string;
};

export default function PersonDetail() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { api, me } = useSession();
  const router = useRouter();

  const [person, setPerson] = useState<Person | null>(null);
  const [loading, setLoading] = useState(true);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const res = await api.GET("/v1/people");
      if (res.data) {
        const found = (res.data as unknown as Person[]).find((p) => p.id === id);
        if (found) setPerson(found);
      }
    } catch {
      setNote("Could not load person.");
    } finally {
      setLoading(false);
    }
  }, [api, id]);

  useEffect(() => {
    void load();
  }, [load]);

  const changeRole = async (newRole: "partner" | "flatmate" | "guest") => {
    if (!id || !isOwner) return;
    try {
      await api.PATCH("/v1/people/{person_id}", {
        params: { path: { person_id: id } },
        body: { role: newRole },
      });
      setPerson((prev) => (prev ? { ...prev, role: newRole } : null));
      setNote(`Role changed to ${newRole}.`);
    } catch {
      setNote("Could not change role.");
    }
  };

  const removePerson = async () => {
    if (!id || !isOwner) return;
    setConfirmRemove(false);
    try {
      await api.DELETE("/v1/people/{person_id}", {
        params: { path: { person_id: id } },
      });
      router.back();
    } catch {
      setNote("Could not remove person.");
    }
  };

  const removeDiscord = async () => {
    if (!id || !isOwner) return;
    try {
      await api.DELETE("/v1/people/{person_id}/discord", {
        params: { path: { person_id: id } },
      });
      setPerson((prev) => (prev ? { ...prev, discord_user: null } : null));
      setNote("Discord link removed.");
    } catch {
      setNote("Could not remove Discord link.");
    }
  };

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to People" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          {person?.display_name ?? "Person"}
        </Text>
      </View>

      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }}>
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : !person ? (
          <Text style={ty.muted}>Person not found.</Text>
        ) : (
          <>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space[4] }}>
              <View
                style={{
                  width: 56,
                  height: 56,
                  borderRadius: radius.full,
                  backgroundColor: color.bg.raised,
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Text style={[ty.h1, { color: color.accent.text }]}>
                  {person.display_name ? person.display_name[0].toUpperCase() : "?"}
                </Text>
              </View>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={ty.h1}>{person.display_name}</Text>
                <Text style={ty.muted}>
                  {person.role.charAt(0).toUpperCase() + person.role.slice(1)}
                </Text>
              </View>
            </View>

            {/* Role Radio Group (if not owner) */}
            {person.role !== "owner" && isOwner && (
              <View style={{ gap: space[2] }}>
                <Text style={ty.caption}>ROLE</Text>
                <View
                  style={{
                    flexDirection: "row",
                    backgroundColor: color.bg.raised,
                    borderRadius: radius.button,
                    padding: 3,
                    gap: 4,
                  }}
                >
                  {(["partner", "flatmate", "guest"] as const).map((r) => {
                    const selected = person.role === r;
                    const label = r.charAt(0).toUpperCase() + r.slice(1);
                    return (
                      <Pressable
                        key={r}
                        accessibilityRole="button"
                        accessibilityLabel={`Role: ${label}`}
                        accessibilityState={{ selected }}
                        onPress={() => void changeRole(r)}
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
                          {label}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
              </View>
            )}

            {/* Devices & Accounts */}
            <Section title="Devices and accounts">
              {person.devices && person.devices.length > 0 ? (
                person.devices.map((d) => (
                  <View key={d.id} style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                    <View>
                      <Text style={ty.bodyMedium}>{d.platform.toUpperCase()}</Text>
                      {d.last_seen && <Text style={ty.caption}>Last seen {d.last_seen}</Text>}
                    </View>
                  </View>
                ))
              ) : (
                <Text style={ty.muted}>No registered phone devices.</Text>
              )}

              {person.discord_user && (
                <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: space[2] }}>
                  <View>
                    <Text style={ty.bodyMedium}>Discord</Text>
                    <Text style={ty.caption}>{person.discord_user}</Text>
                  </View>
                  {isOwner && (
                    <Button title="Unlink" tone="ghost" onPress={() => void removeDiscord()} />
                  )}
                </View>
              )}
            </Section>

            {/* Remove Person Button (if not owner) */}
            {person.role !== "owner" && isOwner && (
              <View style={{ gap: space[2], marginTop: space[4] }}>
                <Button
                  title={`Remove ${person.display_name} from YETI…`}
                  tone="danger"
                  onPress={() => setConfirmRemove(true)}
                />
                <Text style={[ty.caption, { color: color.text.muted }]}>
                  Removing stops sign-in at once, deletes devices, Discord link and voiceprint, sends an export link, and deletes memories and personal notes after 7 days.
                </Text>
              </View>
            )}
          </>
        )}
      </ScrollView>

      {/* Confirmation Modal */}
      <Modal visible={confirmRemove} transparent animationType="fade">
        <View style={{ flex: 1, backgroundColor: overlay.scrim, justifyContent: "flex-end", padding: space[4] }}>
          <View
            style={{
              backgroundColor: color.surface.card,
              borderRadius: radius.card,
              padding: space[5],
              gap: space[3],
              borderWidth: 1,
              borderColor: color.state.danger,
            }}
          >
            <Text style={[ty.h2, { textAlign: "center" }]}>Remove {person?.display_name}?</Text>
            <Text style={[ty.body, { textAlign: "center", color: color.text.secondary }]}>
              Their devices and account access will be revoked immediately.
            </Text>
            <View style={{ gap: space[2], marginTop: space[2] }}>
              <Button title="Remove from YETI" tone="danger" onPress={() => void removePerson()} />
              <Button title="Cancel" tone="secondary" onPress={() => setConfirmRemove(false)} />
            </View>
          </View>
        </View>
      </Modal>
    </Screen>
  );
}

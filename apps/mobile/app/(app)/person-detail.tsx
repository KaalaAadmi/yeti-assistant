import { isLastMethod, LAST_METHOD } from "@yeti/api-client";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  ScrollView,
  Text,
  View,
} from "react-native";
import type { components } from "@yeti/api-client";
import { ChevronLeft } from "lucide-react-native";

import { refused } from "../../src/refused";
import { GRANTS } from "../../src/Invites";
import { AwayScreen, useAway } from "../../src/Away";
import { useSession } from "../../src/session";
import { color, overlay, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen, Section } from "../../src/ui";

type Person = components["schemas"]["PersonOut"];
type Phone = components["schemas"]["PhoneOut"];

const lastSeen = (at: string | null | undefined): string => {
  if (!at) return "Not seen yet";
  const hours = Math.floor((Date.now() - new Date(at).getTime()) / 3_600_000);
  if (hours < 1) return "Last seen just now";
  return hours < 48 ? `Last seen ${hours} h ago` : `Last seen ${Math.floor(hours / 24)} days ago`;
};

export default function PersonDetail() {
  const { id } = useLocalSearchParams<{ id?: string }>();
  const { api, me, fresh } = useSession();
  const router = useRouter();

  const [person, setPerson] = useState<Person | null>(null);
  const [phones, setPhones] = useState<Phone[]>([]);
  const [loading, setLoading] = useState(true);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [lastOne, setLastOne] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const isOwner = me?.role === "owner";
  const away = useAway();

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const res = await api.GET("/v1/people");
      if (res.data) {
        const found = res.data.find((p) => p.id === id);
        if (found) setPerson(found);
      }
      const list = await api.GET("/v1/devices", { params: { query: { person: id } } });
      if (list.data) setPhones(list.data);
    } catch {
      setNote("Could not load person.");
    } finally {
      setLoading(false);
    }
  }, [api, id]);

  // one mounted screen serves every person: start clean each time it is opened
  useFocusEffect(
    useCallback(() => {
      setPerson(null);
      setPhones([]);
      setConfirmRemove(false);
      setLastOne(null);
      setNote(null);
      setLoading(true);
      if (!away) void load();
    }, [id, away, load]),
  );

  // Nothing changes until it is approved (Q70), so the screen keeps what core holds. The change
  // carries the version on screen: core refuses a stale one, says why, and the screen reloads.
  const change = async (body: components["schemas"]["PersonPatch"], asked: string) => {
    if (!person || !isOwner) return;
    const problem = await refused(api.PATCH("/v1/people/{person_id}", { params: { path: { person_id: person.id } }, body: { ...body, version: person.version } }), "Could not ask for that change.");
    if (problem) await load();
    setNote(problem ?? asked);
  };

  const changeRole = (newRole: "partner" | "flatmate" | "guest") => change({ role: newRole }, `Approve the change to ${newRole} in Approvals.`);

  const removePerson = async () => {
    if (!id || !isOwner) return;
    setConfirmRemove(false);
    try {
      const { data } = await api.DELETE("/v1/people/{person_id}", {
        params: { path: { person_id: id } },
      });
      setNote(data ? "Approve the removal in Approvals." : "Could not remove person.");
    } catch {
      setNote("Could not remove person.");
    }
  };

  const toggleGrant = async (grant: (typeof GRANTS)[number][0]) => {
    if (!person) return;
    const has = person.grants.includes(grant);
    const grants = GRANTS.map(([g]) => g).filter((g) => (g === grant ? !has : person.grants.includes(g)));
    await change({ grants }, `Approve the change for ${person.display_name} in Approvals.`);
  };

  const removePhone = async (phone: Phone) => {
    // your own last way to approve takes a second press
    if (lastOne !== phone.id && phone.yours) {
      const keys = await api.GET("/v1/passkeys");
      if (isLastMethod(phone.id, phones, keys.data?.items ?? [])) return setLastOne(phone.id);
    }
    setLastOne(null);
    const problem = await refused(fresh(() => api.DELETE("/v1/devices/{device_id}", { params: { path: { device_id: phone.id } } })), "Could not remove that phone.");
    if (problem) return setNote(problem);
    setPhones((prev) => prev.filter((p) => p.id !== phone.id));
  };

  const removeDiscord = async () => {
    if (!id || !isOwner) return;
    const problem = await refused(api.DELETE("/v1/people/{person_id}/discord", { params: { path: { person_id: id } } }), "Could not remove Discord link.");
    if (problem) return setNote(problem);
    setPerson((prev) => (prev ? { ...prev, discord_linked: false } : null));
    setNote("Discord link removed.");
  };

  if (away) return <AwayScreen />;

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

            {person.role !== "owner" && isOwner && (
              <View style={{ gap: space[2] }}>
                <Text style={ty.caption}>CAN APPROVE</Text>
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
                  {GRANTS.map(([g, label]) => {
                    const on = person.grants.includes(g);
                    return (
                      <Pressable
                        key={g}
                        accessibilityRole="button"
                        accessibilityLabel={`Can approve ${label}`}
                        accessibilityState={{ selected: on }}
                        onPress={() => void toggleGrant(g)}
                        style={{ minHeight: 36, justifyContent: "center", paddingHorizontal: space[3], borderRadius: radius.full, backgroundColor: on ? color.surface.elevated : color.bg.raised }}
                      >
                        <Text style={[ty.caption, { color: on ? color.text.primary : color.text.muted }]}>{label}</Text>
                      </Pressable>
                    );
                  })}
                </View>
              </View>
            )}

            <Section title="Devices">
              {phones.length === 0 ? (
                <Text style={ty.caption}>Web only. No phone is registered.</Text>
              ) : (
                phones.map((ph) => (
                  <View key={ph.id} style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                    <View>
                      <Text style={ty.bodyMedium}>{ph.platform === "ios" ? "iPhone" : "Android phone"}</Text>
                      <Text style={ty.caption}>{lastSeen(ph.last_seen)}</Text>
                    </View>
                    {isOwner && (
                      <Button
                        title={lastOne === ph.id ? "Remove anyway" : "Remove"}
                        accessibilityLabel={lastOne === ph.id ? "Remove anyway" : `Remove ${ph.platform === "ios" ? "iPhone" : "Android phone"}`}
                        tone="ghost"
                        onPress={() => void removePhone(ph)}
                      />
                    )}
                  </View>
                ))
              )}
              {lastOne && <Text accessibilityRole="alert" style={ty.small}>{LAST_METHOD}</Text>}
            </Section>

            <Section title="Accounts">
              {person.email && (
                <View>
                  <Text style={ty.bodyMedium}>Email</Text>
                  <Text style={ty.caption}>{person.email}</Text>
                </View>
              )}
              <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginTop: space[2] }}>
                <View>
                  <Text style={ty.bodyMedium}>Discord</Text>
                  <Text style={ty.caption}>
                    {person.discord_linked ? `${person.discord_name ?? "Account"} · linked` : "Not linked"}
                  </Text>
                </View>
                {isOwner && person.discord_linked && (
                  <Button title="Unlink" tone="ghost" onPress={() => void removeDiscord()} />
                )}
              </View>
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
                  Once approved, removing stops sign-in, deletes devices, Discord link and voiceprint, sends an export link, and deletes memories and personal notes after 7 days.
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
              Once you approve it, their devices and account access are revoked.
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

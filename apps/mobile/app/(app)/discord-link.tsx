import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  ScrollView,
  Text,
  View,
} from "react-native";
import { Check, ChevronLeft, Link2, Unlink } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen, Section } from "../../src/ui";

export default function DiscordLink() {
  const { api, me } = useSession();
  const router = useRouter();
  const [linked, setLinked] = useState<boolean>(false);
  const [handle, setHandle] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/me");
      if (res.data) {
        setLinked(res.data.discord_linked);
        setHandle(res.data.discord_name ?? null);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
    }
  }, [api]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again

  const handleUnlink = async () => {
    try {
      const res = await api.DELETE("/v1/me/discord");
      if (res.response.ok) {
        setLinked(false);
        setHandle(null);
        setNote("Unlinked. Discord treats you as a guest until you link again with /link.");
      } else {
        setNote("Could not unlink Discord.");
      }
    } catch {
      setNote("Could not unlink Discord.");
    }
  };

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Settings" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Discord
        </Text>
      </View>

      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }}>
        <Text style={ty.h1} accessibilityRole="header">Discord</Text>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : (
          <>
            <View
              style={{
                backgroundColor: color.surface.card,
                borderRadius: radius.card,
                borderWidth: 1,
                borderColor: color.border.subtle,
                padding: space[4],
                gap: space[3],
              }}
            >
              <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                <View
                  style={{
                    width: 44,
                    height: 44,
                    borderRadius: radius.full,
                    backgroundColor: color.bg.raised,
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <Text style={[ty.h3, { color: color.accent.text }]}>
                    {handle ? handle[0].toUpperCase() : "D"}
                  </Text>
                </View>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={ty.bodyMedium}>{linked ? (handle ?? "House Discord") : "Not linked"}</Text>
                  <Text style={ty.caption}>{linked ? "Linked to the house Discord" : "Type /link in the house server"}</Text>
                </View>
                <View
                  style={{
                    paddingHorizontal: space[3],
                    paddingVertical: 3,
                    borderRadius: radius.full,
                    backgroundColor: linked ? color.state.successSubtle : color.bg.raised,
                  }}
                >
                  <Text style={[ty.caption, { color: linked ? color.state.success : color.text.muted }]}>
                    {linked ? "Linked" : "Unlinked"}
                  </Text>
                </View>
              </View>

              {linked && (
                <Button
                  title="Unlink Discord"
                  tone="danger"
                  onPress={() => void handleUnlink()}
                />
              )}
            </View>

            <Section title="How linking works">
              <Text style={ty.body}>
                1. Type <Text style={ty.code}>/link</Text> in the house Discord server.
              </Text>
              <Text style={ty.body}>
                2. YETI sends an approval request to your phone.
              </Text>
              <Text style={ty.body}>
                3. Once approved, you can talk to YETI in DMs or mention YETI in channels.
              </Text>
            </Section>
          </>
        )}
      </ScrollView>
    </Screen>
  );
}

import { ChevronRight } from "lucide-react-native";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import Animated from "react-native-reanimated";
import { useRouter } from "expo-router";

import { Orb } from "../src/Orb";
import { fade, useReduceMotion } from "../src/motion";
import { useSession } from "../src/session";
import { color, radius, space, ty } from "../src/theme";
import { Screen } from "../src/ui";
import { UNREACHABLE } from "@yeti/api-client";
import type { components } from "@yeti/api-client";

type DevUser = components["schemas"]["DevUser"];

export default function SignIn() {
  const { api, signIn } = useSession();
  const router = useRouter();
  const reduce = useReduceMotion();
  const [users, setUsers] = useState<DevUser[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);

  useEffect(() => {
    api
      .GET("/v1/dev/users")
      .then(({ data, response }) => {
        if (data) setUsers(data);
        else if (response.status === 404) setProblem("Dev login is switched off on this server. Set YETI_DEV_LOGIN=true.");
        else setProblem("Something went wrong on the server. Please try again.");
      })
      .catch(() => setProblem(UNREACHABLE));
  }, [api]);

  async function pick(u: DevUser) {
    setChosen(u.id);
    await signIn({ role: u.role, name: u.display_name });
    router.replace("/chat");
  }

  return (
    <Screen>
      <Animated.View entering={fade(reduce)} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ padding: space[6], paddingTop: space[9], gap: space[4] }}>
          <View style={{ alignItems: "center", marginBottom: space[2] }}>
            <Orb state="thinking" size={96} />
          </View>
          <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">
            Who's this phone for?
          </Text>
          <Text style={[ty.muted, { textAlign: "center" }]}>
            Development sign-in. The real sign-in replaces this before anyone else moves in.
          </Text>
          {problem && (
            <Text accessibilityRole="alert" style={[ty.small, { color: color.state.danger, textAlign: "center" }]}>
              {problem}
            </Text>
          )}
          {!users && !problem && <Text style={[ty.muted, { textAlign: "center" }]}>Loading…</Text>}
          {(users ?? []).map((u) => (
            <Pressable
              key={u.id}
              accessibilityRole="button"
              accessibilityLabel={`${u.display_name}, ${u.role}`}
              onPress={() => void pick(u)}
              style={{
                flexDirection: "row",
                alignItems: "center",
                gap: space[3],
                paddingVertical: space[3],
                paddingHorizontal: 14,
                borderRadius: radius.card,
                borderWidth: 1,
                borderColor: chosen === u.id ? color.accent.primary : color.border.subtle,
                backgroundColor: chosen === u.id ? color.surface.elevated : color.surface.card,
              }}
            >
              <View style={{ width: 40, height: 40, borderRadius: radius.full, backgroundColor: color.accent.subtle, alignItems: "center", justifyContent: "center" }}>
                <Text style={[ty.h3, { color: color.accent.text }]}>{u.display_name.slice(0, 1)}</Text>
              </View>
              <View style={{ flex: 1 }}>
                <Text style={[ty.body, { fontFamily: "Geist_500Medium" }]}>{u.display_name}</Text>
                <Text style={ty.muted}>{u.role}</Text>
              </View>
              <ChevronRight size={20} color={color.text.muted} strokeWidth={1.75} />
            </Pressable>
          ))}
        </ScrollView>
      </Animated.View>
    </Screen>
  );
}

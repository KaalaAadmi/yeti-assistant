import { ChevronRight } from "lucide-react-native";
import { useCallback, useEffect, useState } from "react";
import { Pressable, ScrollView, Text, View } from "react-native";
import Animated from "react-native-reanimated";
import { useRouter } from "expo-router";
import { createApi, hasMethod, UNREACHABLE } from "@yeti/api-client";
import type { AuthConfig, components } from "@yeti/api-client";

import { Orb } from "../src/Orb";
import { API_URL } from "../src/config";
import { fade, useReduceMotion } from "../src/motion";
import { useSession } from "../src/session";
import { server } from "../src/signIn";
import { color, radius, space, ty } from "../src/theme";
import { Button, Screen } from "../src/ui";

type DevUser = components["schemas"]["DevUser"];

export default function SignIn() {
  const { api, signIn, signInWithAccount, authFetch, problem: refused } = useSession();
  const router = useRouter();
  const reduce = useReduceMotion();
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [users, setUsers] = useState<DevUser[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setProblem(null);
    try {
      const got = await server.config();
      setConfig(got);
      // never in a release build, whatever core says
      if (!__DEV__ || !got.dev_login) return;
      const { data } = await api.GET("/v1/dev/users");
      if (data) setUsers(data);
      else setProblem("Something went wrong on the server. Please try again.");
    } catch {
      setProblem(UNREACHABLE);
    }
  }, [api]);
  useEffect(() => void load(), [load]);

  async function pick(u: DevUser) {
    setChosen(u.id);
    await signIn({ role: u.role, name: u.display_name });
    router.replace("/chat");
  }

  async function account() {
    setProblem(null);
    setBusy(true);
    try {
      if (!(await signInWithAccount())) return;
      // a first sign-in offers the approval key; a guest approves nothing
      const own = createApi(undefined, { baseUrl: API_URL, fetchImpl: authFetch() });
      const [me, phones, keys] = await Promise.all([own.GET("/v1/me"), own.GET("/v1/devices"), own.GET("/v1/passkeys")]);
      const offer = me.data && me.data.role !== "guest" && !hasMethod(phones.data ?? [], keys.data?.items ?? []);
      router.replace(offer ? "/register" : "/chat");
    } catch (error) {
      setProblem(error instanceof TypeError ? UNREACHABLE : (error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const real = !!config?.issuer;
  return (
    <Screen>
      <Animated.View entering={fade(reduce)} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={{ padding: space[6], paddingTop: space[9], gap: space[4] }}>
          <View style={{ alignItems: "center", marginBottom: space[2] }}>
            <Orb state="thinking" size={96} />
          </View>
          <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">
            {real ? "Sign in to YETI" : "Who's this phone for?"}
          </Text>
          {(problem ?? refused) && (
            <Text accessibilityRole="alert" style={[ty.small, { color: color.state.danger, textAlign: "center" }]}>
              {problem ?? refused}
            </Text>
          )}
          {!config && !problem && <Text style={[ty.muted, { textAlign: "center" }]}>Loading…</Text>}
          {!config && problem && <Button title="Try again" tone="secondary" onPress={() => void load()} />}
          {real && <Button title="Sign in" disabled={busy} onPress={() => void account()} />}
          {config && !real && !(__DEV__ && config.dev_login) && (
            <Text style={[ty.muted, { textAlign: "center" }]}>Sign-in isn't set up on this server yet.</Text>
          )}
          {users && (
            <Text style={[ty.muted, { textAlign: "center" }]}>Development sign-in with fake people. Nothing here is real.</Text>
          )}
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

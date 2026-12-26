// `yeti://connect-google?state&code`, from the web page Google's sign-in came back to (Q92). The app
// finishes with its own sign-in, so core refuses a link somebody else started. With `cancelled`,
// the person pressed Cancel at Google and there is nothing to send.
import { useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { Text, View } from "react-native";

import { useSession } from "../src/session";
import { space, ty } from "../src/theme";
import { Button, Screen } from "../src/ui";
import { why } from "../src/OutfitView";

const tried = new Set<string>(); // a state works once, so it is sent once

export default function ConnectGoogle() {
  const { state, code, cancelled } = useLocalSearchParams<{ state?: string; code?: string; cancelled?: string }>();
  const { me, api, problem } = useSession();
  const router = useRouter();
  const [said, setSaid] = useState("Connecting your calendar…");

  useEffect(() => {
    if (cancelled) return setSaid("Nothing was connected.");
    if (me === undefined) return problem ? setSaid(problem) : undefined;
    if (!me) return setSaid("Sign in to the app first, then press Connect again.");
    if (!state || !code) return setSaid("That link isn't complete. Press Connect again.");
    if (tried.has(state)) return;
    tried.add(state);
    void api.POST("/v1/connect/google/finish", { body: { state, code } }).then(
      ({ response, error }) => setSaid(response.ok ? "Your calendar is connected." : why(error)),
      () => setSaid("I can't reach YETI right now."),
    );
  }, [me, api, problem, state, code, cancelled]);

  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
        <Text accessibilityRole="alert" style={[ty.body, { textAlign: "center" }]}>{said}</Text>
        <Button title="Done" onPress={() => router.replace(me ? "/settings" : "/")} />
      </View>
    </Screen>
  );
}

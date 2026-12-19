import { useLocalSearchParams, useRouter } from "expo-router";
import { Text, View } from "react-native";

import { Orb } from "../../src/Orb";
import { FIXED_LINES } from "../../src/push";
import { color, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

/** A simple screen for a notice that is not an approval. The words are the fixed line the push showed. */
export default function Notice() {
  const { kind } = useLocalSearchParams<{ id: string; kind: string }>();
  const router = useRouter();
  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
        <Orb state="idle" size={72} />
        <Text style={ty.h1} accessibilityRole="header">{FIXED_LINES[kind ?? ""] ?? "A notice from YETI"}</Text>
        <Text style={[ty.small, { textAlign: "center", color: color.text.secondary }]}>Open Chat to talk it through.</Text>
        <Button title="Open Chat" onPress={() => router.replace("/chat")} />
      </View>
    </Screen>
  );
}

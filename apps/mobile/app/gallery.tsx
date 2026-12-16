import { useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { useState } from "react";
import { ScrollView, Text, View } from "react-native";

import { Orb, type OrbState } from "../src/Orb";
import { color, radius, space, ty } from "../src/theme";
import { Button, IconButton, Screen } from "../src/ui";

const ORB_STATES: OrbState[] = [
  "idle",
  "thinking",
  "tools",
  "writing",
  "waiting",
  "done",
  "failed",
  "private",
];

export default function Gallery() {
  const router = useRouter();
  const [orbState, setOrbState] = useState<OrbState>("idle");

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Design Gallery
        </Text>
      </View>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[6] }}>
        <View style={{ gap: space[3], alignItems: "center" }}>
          <Text style={ty.caption}>ORB PREVIEW ({orbState.toUpperCase()})</Text>
          <Orb state={orbState} size={96} />
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2], justifyContent: "center" }}>
            {ORB_STATES.map((s) => (
              <Button
                key={s}
                title={s}
                tone={orbState === s ? "primary" : "secondary"}
                onPress={() => setOrbState(s)}
              />
            ))}
          </View>
        </View>

        <View style={{ gap: space[3] }}>
          <Text style={ty.caption}>BUTTONS</Text>
          <Button title="Primary Button" tone="primary" onPress={() => {}} />
          <Button title="Secondary Button" tone="secondary" onPress={() => {}} />
          <Button title="Danger Button" tone="danger" onPress={() => {}} />
        </View>

        <View style={{ gap: space[3] }}>
          <Text style={ty.caption}>CARDS</Text>
          <View
            style={{
              padding: space[4],
              borderRadius: radius.card,
              backgroundColor: color.surface.card,
              borderWidth: 1,
              borderColor: color.border.subtle,
              gap: space[2],
            }}
          >
            <Text style={ty.h3}>Sample Card</Text>
            <Text style={ty.body}>Body text rendered with Geist regular.</Text>
            <Text style={ty.small}>Small secondary text.</Text>
            <Text style={ty.muted}>Muted helper text.</Text>
            <Text style={ty.mono}>Mono text token</Text>
          </View>
        </View>
      </ScrollView>
    </Screen>
  );
}

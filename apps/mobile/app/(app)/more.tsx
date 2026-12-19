import { useRouter } from "expo-router";
import { ChevronRight, Settings as SettingsIcon } from "lucide-react-native";
import { Pressable, ScrollView, Text, View } from "react-native";

import { color, radius, space, ty } from "../../src/theme";
import { Screen } from "../../src/ui";

// Only what exists. Lists, Reminders, Notes and the rest arrive in later milestones, so they aren't shown as dead rows.
export default function More() {
  const router = useRouter();
  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[3] }}>
        <Text style={ty.h1} accessibilityRole="header">More</Text>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Settings"
          onPress={() => router.push("/settings")}
          style={{ flexDirection: "row", alignItems: "center", gap: space[3], minHeight: 56, padding: space[4], borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, backgroundColor: color.surface.card }}
        >
          <SettingsIcon size={22} color={color.text.secondary} strokeWidth={1.75} />
          <View style={{ flex: 1 }}>
            <Text style={ty.body}>Settings</Text>
          </View>
          <ChevronRight size={20} color={color.text.muted} strokeWidth={1.75} />
        </Pressable>
      </ScrollView>
    </Screen>
  );
}

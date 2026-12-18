import { useRouter } from "expo-router";
import { Bell } from "lucide-react-native";
import { Text, View } from "react-native";

import { askForNotices, syncPushToken } from "../../src/push";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

/** Our own words first, so the one iOS prompt is not a surprise. */
export default function NotifyPermission() {
  const { api } = useSession();
  const router = useRouter();
  async function turnOn() {
    if (await askForNotices()) await syncPushToken(api);
    router.back();
  }
  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
        <View style={{ width: 92, height: 92, borderRadius: radius.sheet, backgroundColor: color.accent.subtle, alignItems: "center", justifyContent: "center" }}>
          <Bell size={48} color={color.accent.text} strokeWidth={1.5} />
        </View>
        <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">Turn on notices</Text>
        <Text style={[ty.small, { textAlign: "center" }]}>YETI can tell you when something needs your approval, when a reminder is due and when it's time to leave.</Text>
        <Text style={[ty.muted, { textAlign: "center" }]}>A notice says only that something is waiting. The details stay in the app.</Text>
        <Button title="Turn on notices" onPress={() => void turnOn()} />
        <Button title="Not now" tone="ghost" onPress={() => router.back()} />
      </View>
    </Screen>
  );
}

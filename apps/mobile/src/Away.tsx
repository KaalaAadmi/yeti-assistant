// Arnav off Tailscale: core answers their screens as if they didn't exist, and their reach into other
// people's things is off. Say so, rather than show a failure or a short list.
import { useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { Text, View } from "react-native";

import { useSession } from "./session";
import { space, ty } from "./theme";
import { IconButton, Screen } from "./ui";

export const SHUT = "Turn on Tailscale to open this";

export const useAway = () => !!useSession().me?.away;

export function Shut() {
  return <Text accessibilityRole="alert" style={ty.muted}>{SHUT}</Text>;
}

export function AwayScreen() {
  const router = useRouter();
  return (
    <Screen>
      <View style={{ flexDirection: "row", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
      </View>
      <View style={{ padding: space[5] }}>
        <Shut />
      </View>
    </Screen>
  );
}

export function OnlyYours() {
  return useAway() ? <Text style={ty.small}>Only yours. Turn on Tailscale to see everyone’s.</Text> : null;
}

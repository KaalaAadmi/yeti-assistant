import { Text, View } from "react-native";
import { useRouter } from "expo-router";

import { Orb } from "../src/Orb";
import { useSession } from "../src/session";
import { color, space, ty } from "../src/theme";
import { Button, Screen } from "../src/ui";

export default function SignedOut() {
  const router = useRouter();
  const { signOut } = useSession();
  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
        <Orb state="idle" size={80} />
        <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">You've been signed out</Text>
        <Text style={[ty.small, { textAlign: "center" }]}>
          Your access to this YETI was removed, or your session ended. If that's a mistake, ask Arnav.
        </Text>
        <Button
          title="Sign in again"
          onPress={async () => {
            await signOut();
            router.replace("/sign-in");
          }}
        />
        <Text style={[ty.caption, { textAlign: "center", color: color.text.muted }]}>
          Nothing stays on the phone after sign-out: the approval key and cached chats are deleted.
        </Text>
      </View>
    </Screen>
  );
}

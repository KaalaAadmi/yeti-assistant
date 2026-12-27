import { Text, View } from "react-native";

import { Orb } from "./Orb";
import { useSession } from "./session";
import { space, ty } from "./theme";
import { Button, Screen } from "./ui";

/** While the saved sign-in is being checked. If core can't be asked, say so: never a blank screen. */
export function Starting() {
  const { problem, retry, signOut } = useSession();
  if (!problem) return null;
  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
        <Orb state="failed" size={80} />
        <Text accessibilityRole="alert" style={[ty.small, { textAlign: "center" }]}>{problem}</Text>
        <Button title="Try again" onPress={retry} />
        <Button title="Sign out" tone="ghost" onPress={() => void signOut()} />
      </View>
    </Screen>
  );
}

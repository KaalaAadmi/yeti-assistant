import { useRouter } from "expo-router";
import { ScanFace } from "lucide-react-native";
import { useState } from "react";
import { Text, View } from "react-native";

import { failureCode, registerThisPhone } from "../../src/approvals";
import { success, warning } from "../../src/haptics";
import { Orb } from "../../src/Orb";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

export default function Register() {
  const { api } = useSession();
  const router = useRouter();
  const [simulator, setSimulator] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  async function go() {
    setNote(null);
    try {
      await registerThisPhone(api);
      success();
      router.back();
    } catch (e) {
      warning();
      const code = failureCode(e);
      if (code === "NeedsRealDevice") setSimulator(true);
      else if (code !== "Cancelled") setNote("That didn't work. Please try again.");
    }
  }

  if (simulator) {
    return (
      <Screen>
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
          <Orb state="failed" size={80} />
          <Text style={ty.h1} accessibilityRole="header">Approvals need a real iPhone</Text>
          <Text style={[ty.small, { textAlign: "center" }]}>The Simulator has no Secure Enclave, so it can't make an approval key. Everything else works here.</Text>
          <Button title="Back to chat" tone="secondary" onPress={() => router.replace("/chat")} />
        </View>
      </Screen>
    );
  }
  return (
    <Screen>
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
        <View style={{ width: 92, height: 92, borderRadius: radius.sheet, backgroundColor: color.accent.subtle, alignItems: "center", justifyContent: "center" }}>
          <ScanFace size={48} color={color.accent.text} strokeWidth={1.5} />
        </View>
        <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">Approve from this iPhone</Text>
        <Text style={[ty.small, { textAlign: "center" }]}>YETI makes a key that never leaves this phone's Secure Enclave. Approving anything asks for your face.</Text>
        <Text style={[ty.muted, { textAlign: "center" }]}>If you change your Face ID, the key stops working and you register again.</Text>
        {note && <Text accessibilityRole="alert" style={[ty.small, { color: color.state.danger }]}>{note}</Text>}
        <Button title="Register with Face ID" onPress={() => void go()} />
        <Button title="Not now" tone="ghost" onPress={() => router.back()} />
      </View>
    </Screen>
  );
}

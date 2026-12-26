import { useRouter } from "expo-router";
import { ScanFace } from "lucide-react-native";
import { useState } from "react";
import { Text, View } from "react-native";

import { failureCode, registerThisPhone } from "../../src/approvals";
import { syncPushToken } from "../../src/push";
import { success, warning } from "../../src/haptics";
import { Orb } from "../../src/Orb";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

export default function Register() {
  const { api, fresh, freshFirst } = useSession();
  const router = useRouter();
  const [simulator, setSimulator] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  // straight after sign-in there is nothing to go back to
  const leave = () => (router.canGoBack() ? router.back() : router.replace("/chat"));
  const [waiting, setWaiting] = useState<string | null>(null);

  async function go() {
    setNote(null);
    try {
      if (!(await freshFirst())) return;
      const phone = await registerThisPhone(api, fresh);
      void syncPushToken(api).catch(() => {});
      success();
      if (phone.status === "pending") setWaiting(phone.id.slice(0, 4).toUpperCase());
      else leave();
    } catch (e) {
      warning();
      const code = failureCode(e);
      if (code === "NeedsRealDevice") setSimulator(true);
      else if (code !== "Cancelled") setNote("That didn't work. Please try again.");
    }
  }

  if (waiting) {
    return (
      <Screen>
        <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
          <Orb state="waiting" size={80} />
          <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">One more step</Text>
          <Text style={[ty.small, { textAlign: "center" }]}>Approve this iPhone on a device you already approve with. The code there must be {waiting}.</Text>
          <Text style={[ty.muted, { textAlign: "center" }]}>No longer have that device, or signed out of it? Remove it in Settings, then register this iPhone again.</Text>
          <Button title="Done" onPress={leave} />
        </View>
      </Screen>
    );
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
        <Button title="Not now" tone="ghost" onPress={leave} />
      </View>
    </Screen>
  );
}

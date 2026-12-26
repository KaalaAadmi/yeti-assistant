import { Geist_400Regular, Geist_500Medium, Geist_600SemiBold } from "@expo-google-fonts/geist";
import { GeistMono_400Regular } from "@expo-google-fonts/geist-mono";
import { Sora_600SemiBold, Sora_700Bold } from "@expo-google-fonts/sora";
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect, useState } from "react";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { InAppNotices } from "../src/InAppNotices";
import { LiveProvider } from "../src/live";
import { PushBridge } from "../src/PushBridge";
import { SessionProvider } from "../src/session";
import { color, motion } from "../src/theme";
import { Button, Screen } from "../src/ui";
import { forgetOldInstall } from "../src/freshInstall";

export default function Root() {
  const [loaded] = useFonts({ Sora_600SemiBold, Sora_700Bold, Geist_400Regular, Geist_500Medium, Geist_600SemiBold, GeistMono_400Regular });
  // nothing below is mounted, so nothing reads the Keychain, until a new install has cleared it
  const [clean, setClean] = useState<boolean | null>(null);
  const [tries, setTries] = useState(0);
  useEffect(() => void forgetOldInstall().then(() => setClean(true), () => setClean(false)), [tries]);
  if (!loaded || clean === null) return null;
  if (!clean)
    return (
      <Screen>
        <Button title="Try again" onPress={() => { setClean(null); setTries((n) => n + 1); }} />
      </Screen>
    );
  return (
    <GestureHandlerRootView style={{ flex: 1 }}>
    <SafeAreaProvider>
      <SessionProvider>
        <LiveProvider>
          <StatusBar style="light" />
          <PushBridge />
          <InAppNotices />
          <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: color.bg.base }, animation: "fade", animationDuration: motion.emphasisMs }} />
        </LiveProvider>
      </SessionProvider>
    </SafeAreaProvider>
    </GestureHandlerRootView>
  );
}

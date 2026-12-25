import { Geist_400Regular, Geist_500Medium, Geist_600SemiBold } from "@expo-google-fonts/geist";
import { GeistMono_400Regular } from "@expo-google-fonts/geist-mono";
import { Sora_600SemiBold, Sora_700Bold } from "@expo-google-fonts/sora";
import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { GestureHandlerRootView } from "react-native-gesture-handler";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { InAppNotices } from "../src/InAppNotices";
import { LiveProvider } from "../src/live";
import { PushBridge } from "../src/PushBridge";
import { SessionProvider } from "../src/session";
import { color, motion } from "../src/theme";

export default function Root() {
  const [loaded] = useFonts({ Sora_600SemiBold, Sora_700Bold, Geist_400Regular, Geist_500Medium, Geist_600SemiBold, GeistMono_400Regular });
  if (!loaded) return null;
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

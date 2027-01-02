import type { ExpoConfig } from "expo/config";
import tokens from "../../docs/design/tokens.json";
const { color } = tokens;

// Plain http to core is allowed only in the development build, and only for core's own host.
// Release profiles (preview, production) get no exception, so they need an https address.
const dev = process.env.APP_VARIANT === "development";
const apiUrl = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";
const host = new URL(apiUrl).hostname;
// ATS already lets plain http through to IP addresses and to localhost. A Tailscale name needs an entry.
const needsException = dev && !/^[\d.]+$/.test(host) && host !== "localhost";

const config: ExpoConfig = {
  name: dev ? "YETI Dev" : "YETI",
  slug: "yeti",
  scheme: "yeti",
  version: "0.1.0",
  orientation: "portrait",
  userInterfaceStyle: "dark",
  icon: "./assets/icon.png",
  ios: {
    bundleIdentifier: dev ? "dev.yeti.assistant.dev" : "dev.yeti.assistant",
    supportsTablet: false,
    infoPlist: {
      NSFaceIDUsageDescription:
        "YETI asks for Face ID to approve things from this iPhone.",
      ITSAppUsesNonExemptEncryption: false,
      // The dev client draws a floating gear over every screen. It is not part of the app, so it starts off.
      ...(dev && { EXDevMenuShowFloatingActionButton: false }),
      ...(needsException && {
        NSAppTransportSecurity: {
          NSExceptionDomains: {
            [host]: { NSExceptionAllowsInsecureHTTPLoads: true },
          },
        },
      }),
    },
  },
  android: {
    package: dev ? "dev.yeti.assistant.dev" : "dev.yeti.assistant",
    permissions: ["USE_BIOMETRIC"],
    adaptiveIcon: {
      foregroundImage: "./assets/android-icon-foreground.png",
      monochromeImage: "./assets/android-icon-monochrome.png",
      backgroundColor: color.bg.base,
    },
  },
  plugins: [
    "expo-router",
    "expo-secure-store",
    // recording and playing stop when the app is left
    [
      "expo-audio",
      {
        microphonePermission:
          "YETI listens only while you hold the mic button.",
        enableBackgroundPlayback: false,
        enableBackgroundRecording: false,
      },
    ],
    // development builds use Apple's sandbox, preview and production the real service
    [
      "expo-notifications",
      {
        mode: dev ? "development" : "production",
        icon: "./assets/notification-icon.png",
        color: color.accent.primary,
      },
    ],
    [
      "expo-splash-screen",
      {
        image: "./assets/splash-icon.png",
        imageWidth: 200,
        resizeMode: "contain",
        backgroundColor: color.bg.base,
      },
    ],
    ["expo-build-properties", { android: { usesCleartextTraffic: dev } }],
    [
      "expo-font",
      {
        fonts: [
          "./node_modules/@expo-google-fonts/sora/600SemiBold/Sora_600SemiBold.ttf",
          "./node_modules/@expo-google-fonts/sora/700Bold/Sora_700Bold.ttf",
          "./node_modules/@expo-google-fonts/geist/400Regular/Geist_400Regular.ttf",
          "./node_modules/@expo-google-fonts/geist/500Medium/Geist_500Medium.ttf",
          "./node_modules/@expo-google-fonts/geist/600SemiBold/Geist_600SemiBold.ttf",
          "./node_modules/@expo-google-fonts/geist-mono/400Regular/GeistMono_400Regular.ttf",
        ],
      },
    ],
  ],
  experiments: { typedRoutes: true },
  owner: "kaalaaadmi",
  extra: { apiUrl, eas: { projectId: "c0f3a40b-cb4e-47bf-90c0-026a3e607103" } },
};

export default config;

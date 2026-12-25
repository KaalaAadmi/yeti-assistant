// Every colour, size and duration in the app comes from @yeti/design-tokens. No screen holds a raw value.
import { color, font, motion, overlay, radius, space, type, touchTargetMin } from "@yeti/design-tokens";
import type { TextStyle } from "react-native";

export const white = "#FFFFFF";

export { color, motion, overlay, radius, space, touchTargetMin, type };

/** Loaded by expo-font in app/_layout.tsx. Keys are the family names used below. */
export const family = {
  heading: "Sora_600SemiBold",
  body: "Geist_400Regular",
  bodyMedium: "Geist_500Medium",
  bodyStrong: "Geist_600SemiBold",
  mono: "GeistMono_400Regular",
} as const;

const role = (name: keyof typeof type.phone, face: string): TextStyle => ({
  fontFamily: face,
  fontSize: type.phone[name][0],
  lineHeight: type.phone[name][1],
  color: color.text.primary,
});

export const ty = {
  display: role("display", family.heading),
  h1: role("h1", family.heading),
  h2: role("h2", family.heading),
  h3: role("h3", family.bodyStrong),
  body: role("body", family.body),
  bodyMedium: role("body", family.bodyMedium),
  small: { ...role("small", family.body), color: color.text.secondary },
  muted: { ...role("small", family.body), color: color.text.muted },
  caption: { ...role("caption", family.bodyMedium), color: color.text.muted },
  mono: { ...role("mono", family.mono), color: color.text.muted },
  code: role("mono", family.mono),
} as const;

export const fontNames = font;

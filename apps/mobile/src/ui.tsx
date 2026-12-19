import type { LucideIcon } from "lucide-react-native";
import type { ReactNode } from "react";
import { Pressable, Text, View, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { color, radius, space, touchTargetMin, ty } from "./theme";

/** A round or square button with only an icon. It must have a label for screen readers. */
export function IconButton({ icon: Icon, label, onPress, tint = color.text.secondary, size = 24, style }: { icon: LucideIcon; label: string; onPress?: () => void; tint?: string; size?: number; style?: ViewStyle }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      hitSlop={space[2]}
      style={[{ minWidth: touchTargetMin, minHeight: touchTargetMin, alignItems: "center", justifyContent: "center" }, style]}
    >
      <Icon size={size} color={tint} strokeWidth={1.75} />
    </Pressable>
  );
}

type Tone = "primary" | "secondary" | "ghost" | "danger";
const TONES: Record<Tone, { bg: string; border: string; text: string }> = {
  primary: { bg: color.accent.primary, border: color.accent.primary, text: color.text.onAccent },
  secondary: { bg: color.surface.card, border: color.border.strong, text: color.text.primary },
  ghost: { bg: "transparent", border: "transparent", text: color.text.secondary },
  danger: { bg: color.state.dangerSubtle, border: color.state.danger, text: color.state.danger },
};

export function Button({ title, accessibilityLabel, onPress, tone = "primary", icon: Icon, disabled, style }: { title: string; accessibilityLabel?: string; onPress?: () => void; tone?: Tone; icon?: LucideIcon; disabled?: boolean; style?: ViewStyle }) {
  const t = TONES[tone];
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel ?? title}
      accessibilityState={{ disabled: !!disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        {
          minHeight: 50,
          borderRadius: radius.button,
          borderWidth: 1,
          borderColor: t.border,
          backgroundColor: pressed && tone === "primary" ? color.accent.pressed : t.bg,
          opacity: disabled ? 0.5 : 1,
          flexDirection: "row",
          gap: space[2],
          alignItems: "center",
          justifyContent: "center",
          paddingHorizontal: space[5],
        },
        style,
      ]}
    >
      {Icon && <Icon size={20} color={t.text} strokeWidth={1.75} />}
      <Text style={[ty.h3, { color: t.text }]}>{title}</Text>
    </Pressable>
  );
}

/** A page with the base background and the top safe area. Tabs and sheets handle the bottom themselves. */
export function Screen({ children, bottom = false, style }: { children: ReactNode; bottom?: boolean; style?: ViewStyle }) {
  const insets = useSafeAreaInsets();
  return (
    <View style={[{ flex: 1, backgroundColor: color.bg.base, paddingTop: insets.top, paddingBottom: bottom ? insets.bottom : 0 }, style]}>{children}</View>
  );
}

export function Banner({ text, sub, tone = "danger" }: { text: string; sub?: string; tone?: "danger" | "info" }) {
  const c = tone === "danger" ? { bg: color.state.dangerSubtle, fg: color.state.danger } : { bg: color.surface.card, fg: color.state.info };
  return (
    <View accessibilityRole="alert" style={{ backgroundColor: c.bg, paddingHorizontal: space[4], paddingVertical: space[3] }}>
      <Text style={[ty.small, { color: c.fg }]}>{text}</Text>
      {sub ? <Text style={[ty.caption, { color: c.fg }]}>{sub}</Text> : null}
    </View>
  );
}

/** A titled card of rows, as used in Settings. */
export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <View style={{ gap: space[2] }}>
      <Text style={ty.caption} accessibilityRole="header">{title.toUpperCase()}</Text>
      <View style={{ backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, padding: space[4], gap: space[3] }}>{children}</View>
    </View>
  );
}

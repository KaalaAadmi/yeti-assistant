import { useRouter } from "expo-router";
import {
  Activity,
  Bell,
  Boxes,
  ChartColumn,
  Brain,
  CheckSquare,
  ChevronRight,
  Cpu,
  FileText,
  Film,
  History,
  Settings as SettingsIcon,
  Sparkles,
  Users,
  Shirt,
} from "lucide-react-native";
import { Pressable, ScrollView, Text, View } from "react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Screen } from "../../src/ui";

export default function More() {
  const router = useRouter();
  const { me } = useSession();
  const isOwner = me?.role === "owner";

  const yours = [
    { label: "Lists", sub: "Shopping · Shared lists", icon: CheckSquare, path: "/lists" },
    { label: "Reminders", sub: "Reminders & Timers", icon: Bell, path: "/reminders" },
    { label: "Notes", sub: "Personal & Shared notes", icon: FileText, path: "/notes" },
    { label: "Memory", sub: "Your memory bank", icon: Brain, path: "/memory" },
    ...(isOwner ? [{ label: "Wardrobe", sub: "Clothes & outfits", icon: Shirt, path: "/wardrobe" }] : []),
    { label: "Media", sub: "Seerr & Jellyfin requests", icon: Film, path: "/media" },
    { label: "History", sub: "Activity & Command log", icon: History, path: "/history" },
  ];

  const ownerTools = [
    { label: "Proposals", sub: "Review system proposals", icon: Sparkles, path: "/proposals" },
    { label: "Connectors", sub: "Integration health", icon: Cpu, path: "/connectors" },
    { label: "Services", sub: "Apps on your boxes", icon: Boxes, path: "/services" },
    { label: "System", sub: "What YETI depends on", icon: Activity, path: "/system" },
    { label: "Usage", sub: "This month's counts", icon: ChartColumn, path: "/usage" },
  ];

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }}>
        <Text style={ty.h1} accessibilityRole="header">More</Text>

        {/* Yours */}
        <View style={{ gap: space[2] }}>
          <Text style={ty.caption}>YOURS</Text>
          <View style={{ borderRadius: radius.card, backgroundColor: color.surface.card, overflow: "hidden" }}>
            {yours.map((item, idx) => {
              const Icon = item.icon;
              return (
                <Pressable
                  key={item.label}
                  accessibilityRole="button"
                  accessibilityLabel={item.label}
                  onPress={() => router.push(item.path as never)}
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space[3],
                    minHeight: 52,
                    paddingHorizontal: space[4],
                    paddingVertical: space[2],
                    borderTopWidth: idx > 0 ? 1 : 0,
                    borderTopColor: color.border.subtle,
                  }}
                >
                  <View
                    style={{
                      width: 32,
                      height: 32,
                      borderRadius: radius.sm,
                      backgroundColor: color.bg.raised,
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    <Icon size={18} color={color.accent.text} strokeWidth={1.75} />
                  </View>
                  <View style={{ flex: 1 }}>
                    <Text style={ty.bodyMedium}>{item.label}</Text>
                    <Text style={ty.caption}>{item.sub}</Text>
                  </View>
                  <ChevronRight size={18} color={color.text.muted} strokeWidth={1.75} />
                </Pressable>
              );
            })}
          </View>
        </View>

        {/* House / Owner only */}
        {isOwner && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.caption}>HOUSE · OWNER ONLY</Text>
            <View style={{ borderRadius: radius.card, backgroundColor: color.surface.card, overflow: "hidden" }}>
              <Pressable
                accessibilityRole="button"
                accessibilityLabel="People"
                onPress={() => router.push("/people" as never)}
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  gap: space[3],
                  minHeight: 52,
                  paddingHorizontal: space[4],
                  paddingVertical: space[2],
                }}
              >
                <View
                  style={{
                    width: 32,
                    height: 32,
                    borderRadius: radius.sm,
                    backgroundColor: color.bg.raised,
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <Users size={18} color={color.accent.text} strokeWidth={1.75} />
                </View>
                <View style={{ flex: 1 }}>
                  <Text style={ty.bodyMedium}>People</Text>
                  <Text style={ty.caption}>Members & permissions</Text>
                </View>
                <ChevronRight size={18} color={color.text.muted} strokeWidth={1.75} />
              </Pressable>

              {ownerTools.map((item) => {
                const Icon = item.icon;
                return (
                  <Pressable
                    key={item.label}
                    accessibilityRole="button"
                    accessibilityLabel={item.label}
                    onPress={() => router.push(item.path as never)}
                    style={{
                      flexDirection: "row",
                      alignItems: "center",
                      gap: space[3],
                      minHeight: 52,
                      paddingHorizontal: space[4],
                      paddingVertical: space[2],
                      borderTopWidth: 1,
                      borderTopColor: color.border.subtle,
                    }}
                  >
                    <View
                      style={{
                        width: 32,
                        height: 32,
                        borderRadius: radius.sm,
                        backgroundColor: color.bg.raised,
                        alignItems: "center",
                        justifyContent: "center",
                      }}
                    >
                      <Icon size={18} color={color.accent.text} strokeWidth={1.75} />
                    </View>
                    <View style={{ flex: 1 }}>
                      <Text style={ty.bodyMedium}>{item.label}</Text>
                      <Text style={ty.caption}>{item.sub}</Text>
                    </View>
                    <ChevronRight size={18} color={color.text.muted} strokeWidth={1.75} />
                  </Pressable>
                );
              })}
            </View>
          </View>
        )}

        {/* Settings */}
        <View style={{ borderRadius: radius.card, backgroundColor: color.surface.card, overflow: "hidden" }}>
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Settings"
            onPress={() => router.push("/settings")}
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: space[3],
              minHeight: 52,
              paddingHorizontal: space[4],
              paddingVertical: space[2],
            }}
          >
            <View
              style={{
                width: 32,
                height: 32,
                borderRadius: radius.sm,
                backgroundColor: color.bg.raised,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <SettingsIcon size={18} color={color.text.secondary} strokeWidth={1.75} />
            </View>
            <View style={{ flex: 1 }}>
              <Text style={ty.bodyMedium}>Settings</Text>
            </View>
            <ChevronRight size={18} color={color.text.muted} strokeWidth={1.75} />
          </Pressable>
        </View>
      </ScrollView>
    </Screen>
  );
}

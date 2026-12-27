import { Redirect, Tabs } from "expo-router";
import { Home as HomeIcon, Menu, MessageCircle, ShieldCheck, Sun } from "lucide-react-native";
import { Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { useApprovalCount } from "../../src/useApprovalCount";
import { useSession } from "../../src/session";
import { Starting } from "../../src/Starting";
import { color, family, radius, type, ty } from "../../src/theme";

function Badge({ n }: { n: number }) {
  if (!n) return null;
  return (
    <View
      accessibilityLabel={`${n} waiting`}
      style={{
        position: "absolute",
        top: -4,
        left: 18,
        minWidth: 18,
        height: 18,
        paddingHorizontal: 5,
        borderRadius: radius.full,
        backgroundColor: color.accent.primary,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <Text style={[ty.caption, { color: color.text.onAccent }]}>{n}</Text>
    </View>
  );
}

export default function AppLayout() {
  const { me, removed } = useSession();
  const insets = useSafeAreaInsets();
  const waiting = useApprovalCount();

  if (me === undefined) return <Starting />;
  if (!me) return <Redirect href={removed ? "/signed-out" : "/sign-in"} />;

  const guest = me.role === "guest";

  return (
    <Tabs
      backBehavior="history"
      screenOptions={{
        headerShown: false,
        sceneStyle: { backgroundColor: color.bg.base },
        tabBarActiveTintColor: color.accent.text,
        tabBarInactiveTintColor: color.text.muted,
        tabBarLabelStyle: { fontFamily: family.bodyMedium, fontSize: type.phone.caption[0] },
        // A guest sees no tab bar at all.
        tabBarStyle: guest
          ? { display: "none" }
          : {
              backgroundColor: color.bg.raised,
              borderTopColor: color.border.subtle,
              borderTopWidth: 1,
              paddingBottom: Math.max(insets.bottom, 8),
            },
      }}
    >
      <Tabs.Screen
        name="chat"
        options={{
          title: "Chat",
          tabBarIcon: ({ color: c }) => <MessageCircle size={24} color={c} strokeWidth={1.75} />,
        }}
      />
      <Tabs.Screen
        name="today"
        options={{
          title: "Today",
          href: guest ? null : undefined,
          tabBarIcon: ({ color: c }) => <Sun size={24} color={c} strokeWidth={1.75} />,
        }}
      />
      <Tabs.Screen
        name="approvals"
        options={{
          title: "Approvals",
          href: guest ? null : undefined,
          tabBarIcon: ({ color: c }) => (
            <View>
              <ShieldCheck size={24} color={c} strokeWidth={1.75} />
              <Badge n={waiting} />
            </View>
          ),
        }}
      />
      <Tabs.Screen
        name="home"
        options={{
          title: "Home",
          href: guest ? null : undefined,
          tabBarIcon: ({ color: c }) => <HomeIcon size={24} color={c} strokeWidth={1.75} />,
        }}
      />
      <Tabs.Screen
        name="more"
        options={{
          title: "More",
          href: guest ? null : undefined,
          tabBarIcon: ({ color: c }) => <Menu size={24} color={c} strokeWidth={1.75} />,
        }}
      />
      <Tabs.Screen name="light" options={{ href: null }} />
      <Tabs.Screen name="routines" options={{ href: null }} />
      <Tabs.Screen name="routine" options={{ href: null }} />
      <Tabs.Screen name="lists" options={{ href: null }} />
      <Tabs.Screen name="reminders" options={{ href: null }} />
      <Tabs.Screen name="notes" options={{ href: null }} />
      <Tabs.Screen name="note-detail" options={{ href: null }} />
      <Tabs.Screen name="memory" options={{ href: null }} />
      <Tabs.Screen name="media" options={{ href: null }} />
      <Tabs.Screen name="wardrobe" options={{ href: null }} />
      <Tabs.Screen name="people" options={{ href: null }} />
      <Tabs.Screen name="person-detail" options={{ href: null }} />
      <Tabs.Screen name="history" options={{ href: null }} />
      <Tabs.Screen name="proposals" options={{ href: null }} />
      <Tabs.Screen name="connectors" options={{ href: null }} />
      <Tabs.Screen name="services" options={{ href: null }} />
      <Tabs.Screen name="system" options={{ href: null }} />
      <Tabs.Screen name="usage" options={{ href: null }} />
      <Tabs.Screen name="discord-link" options={{ href: null }} />
      <Tabs.Screen name="settings" options={{ href: null }} />
      <Tabs.Screen name="register" options={{ href: null }} />
      <Tabs.Screen name="notify" options={{ href: null }} />
      <Tabs.Screen name="notice" options={{ href: null }} />
    </Tabs>
  );
}

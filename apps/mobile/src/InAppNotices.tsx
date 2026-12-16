import { useRouter } from "expo-router";
import { Check, X } from "lucide-react-native";
import { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import Animated from "react-native-reanimated";

import { useLive } from "./live";
import { rise, useReduceMotion } from "./motion";
import { Orb, type OrbState } from "./Orb";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button } from "./ui";

export type InAppNotice = {
  id: string;
  kind: "reminder" | "brief" | "night_before" | "running_late" | "approval" | "general";
  title: string;
  subtitle: string;
  orbState?: OrbState;
  actions?: Array<{ label: string; action: string; tone?: "primary" | "secondary" | "danger" }>;
};

export function InAppNotices() {
  const { api } = useSession();
  const { pulse } = useLive();
  const router = useRouter();
  const reduce = useReduceMotion();
  const [notices, setNotices] = useState<InAppNotice[]>([]);

  useEffect(() => {
    // If needed, notices can also be loaded or pushed via live pulses.
  }, [pulse]);

  const dismiss = (id: string) => {
    setNotices((prev) => prev.filter((n) => n.id !== id));
  };

  const act = async (noticeId: string, actionName: string) => {
    try {
      await api.POST("/v1/notices/{notice_id}/actions/{action}", {
        params: { path: { notice_id: noticeId, action: actionName } },
      });
    } finally {
      dismiss(noticeId);
    }
  };

  if (notices.length === 0) return null;

  return (
    <View
      pointerEvents="box-none"
      style={{
        position: "absolute",
        top: space[8],
        left: space[3],
        right: space[3],
        zIndex: 9999,
        gap: space[2],
      }}
    >
      {notices.slice(0, 3).map((n) => (
        <Animated.View
          key={n.id}
          entering={rise(reduce)}
          style={{
            padding: space[4],
            gap: space[3],
            borderRadius: radius.bubble,
            backgroundColor: color.surface.elevated,
            borderWidth: 1,
            borderColor: color.border.subtle,
          }}
        >
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
            <Orb state={n.orbState ?? "idle"} size={28} />
            <View style={{ flex: 1 }}>
              <Text style={ty.h3}>{n.title}</Text>
              <Text style={ty.small}>{n.subtitle}</Text>
            </View>
            <Pressable accessibilityRole="button" accessibilityLabel="Dismiss" onPress={() => dismiss(n.id)}>
              <X size={18} color={color.text.muted} strokeWidth={1.75} />
            </Pressable>
          </View>

          {n.kind === "approval" ? (
            <Button
              title="View approval"
              tone="primary"
              onPress={() => {
                dismiss(n.id);
                router.push("/approvals");
              }}
            />
          ) : (
            n.actions &&
            n.actions.length > 0 && (
              <View style={{ flexDirection: "row", gap: space[2], paddingLeft: space[7] }}>
                {n.actions.map((a) => (
                  <Button
                    key={a.action}
                    title={a.label}
                    tone={a.tone ?? "secondary"}
                    icon={a.action === "done" ? Check : undefined}
                    onPress={() => void act(n.id, a.action)}
                  />
                ))}
              </View>
            )
          )}
        </Animated.View>
      ))}
    </View>
  );
}

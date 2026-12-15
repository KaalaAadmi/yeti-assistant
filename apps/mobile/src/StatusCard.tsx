import { Check } from "lucide-react-native";
import { Text, View } from "react-native";
import Animated from "react-native-reanimated";
import { type Request, type Status, label } from "@yeti/api-client";
import type { OrbState } from "@yeti/design-tokens";

import { Orb } from "./Orb";
import { rise, useReduceMotion } from "./motion";
import { color, radius, space, ty } from "./theme";

const ORB: Record<Status, OrbState> = {
  queued: "idle",
  thinking: "thinking",
  searching: "thinking",
  using_tools: "tools",
  waiting_approval: "waiting",
  writing: "writing",
  done: "done",
  failed: "failed",
};

/** One orb per request and one row per sub-agent, like the "Using tools" card in the design. */
export function StatusCard({ request }: { request: Request }) {
  const reduce = useReduceMotion();
  const waiting = request.status === "done" && request.outcome === "awaiting_approval";
  const orb = waiting ? "waiting" : ORB[request.status];
  return (
    <Animated.View entering={rise(reduce)} style={{ backgroundColor: color.bg.raised, borderRadius: radius.bubble, padding: space[3], gap: space[2] }}>
      <View accessibilityLiveRegion="polite" style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
        <Orb state={orb} size={32} label={label(request)} />
        <Text style={ty.h3}>{label(request)}</Text>
      </View>
      {request.agents.map((a) => (
        <View key={a.run_id} style={{ flexDirection: "row", alignItems: "center", gap: space[2], paddingLeft: 44 }}>
          {a.status === "done" ? <Check size={14} color={color.state.success} strokeWidth={2} /> : <Orb state="thinking" size={12} />}
          <Text style={[ty.small, { flex: 1 }]} numberOfLines={1}>
            {a.task}
          </Text>
        </View>
      ))}
    </Animated.View>
  );
}

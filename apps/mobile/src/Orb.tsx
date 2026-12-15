import type { OrbState } from "@yeti/design-tokens";
import { View } from "react-native";

import { useReduceMotion } from "./motion";
import OrbDom from "./orb-dom";

/** Pad so the glow isn't clipped by the web view. */
const GLOW_ROOM = 1.6;

export function Orb({ state, size = 32, label }: { state: OrbState; size?: number; label?: string }) {
  const still = useReduceMotion();
  const box = Math.round(size * GLOW_ROOM);
  return (
    <View
      accessible={!!label}
      accessibilityLabel={label}
      accessibilityRole={label ? "image" : undefined}
      importantForAccessibility={label ? "yes" : "no-hide-descendants"}
      style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}
      pointerEvents="none"
    >
      <View style={{ width: box, height: box, alignItems: "center", justifyContent: "center" }}>
        <OrbDom
          state={state}
          size={size}
          still={still}
          dom={{ style: { width: box, height: box, backgroundColor: "transparent" }, scrollEnabled: false, bounces: false }}
        />
      </View>
    </View>
  );
}

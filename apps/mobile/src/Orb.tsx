import type { OrbState } from "@yeti/design-tokens";
import { View } from "react-native";

import { useReduceMotion } from "./motion";
import OrbDom from "./orb-dom";

/** Room on each side so the glow isn't clipped by the web view. The largest glow blur is 22. */
const GLOW_MARGIN = 28;

export function Orb({ state, size = 32, label }: { state: OrbState; size?: number; label?: string }) {
  const still = useReduceMotion();
  const box = size + 2 * GLOW_MARGIN;
  return (
    <View
      accessible={!!label}
      accessibilityLabel={label}
      accessibilityRole={label ? "image" : undefined}
      importantForAccessibility={label ? "yes" : "no-hide-descendants"}
      style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}
      pointerEvents="none"
    >
      <View style={{ width: box, height: box }}>
        <OrbDom
          state={state}
          size={size}
          still={still}
          dom={{
            containerStyle: { width: box, height: box },
            style: { backgroundColor: "transparent" },
            matchContents: false,
            scrollEnabled: false,
            bounces: false,
          }}
        />
      </View>
    </View>
  );
}

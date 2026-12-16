// Reference CSS: ios-source/*.dc.html (.orb, .o-*) and DESIGN.md section 4.
// Drawn natively with react-native-svg radial gradients and Reanimated (no webview, no blur filter dependency).
import { motion, orbGlow, orbStates, type OrbState } from "@yeti/design-tokens";
import { useEffect } from "react";
import { View } from "react-native";
import Animated, {
  Easing,
  cancelAnimation,
  useAnimatedStyle,
  useSharedValue,
  withRepeat,
  withSequence,
  withTiming,
} from "react-native-reanimated";
import Svg, { Circle, Defs, RadialGradient, Stop } from "react-native-svg";

import { useReduceMotion } from "./motion";
import { white } from "./theme";

export type { OrbState };

export function Orb({
  state,
  size = 32,
  label,
  testID,
}: {
  state: OrbState;
  size?: number;
  label?: string;
  testID?: string;
}) {
  const still = useReduceMotion();
  const [colorA, colorB, colorC] = orbStates[state] ?? orbStates.idle;
  const glow = orbGlow[state] ?? orbGlow.idle;

  const scale = useSharedValue(1);
  const rotation = useSharedValue(0);

  useEffect(() => {
    cancelAnimation(scale);
    cancelAnimation(rotation);

    if (still || state === "failed") {
      scale.value = 1;
      rotation.value = 0;
      return;
    }

    if (state === "tools") {
      scale.value = 1;
      rotation.value = 0;
      rotation.value = withRepeat(
        withTiming(360, { duration: motion.orbSwirlMs, easing: Easing.linear }),
        -1,
        false,
      );
      return;
    }

    if (state === "done") {
      rotation.value = 0;
      scale.value = 0.6;
      scale.value = withTiming(1, {
        duration: motion.emphasisMs,
        easing: Easing.bezier(0.2, 0.8, 0.2, 1.4),
      });
      return;
    }

    // Default: breathe animation (idle or thinking/writing/waiting/private)
    const ms = state === "idle" ? motion.idleBreatheMs : motion.orbBreatheMs;
    rotation.value = 0;
    scale.value = 1;
    scale.value = withRepeat(
      withSequence(
        withTiming(1.06, { duration: ms / 2, easing: Easing.inOut(Easing.ease) }),
        withTiming(1, { duration: ms / 2, easing: Easing.inOut(Easing.ease) }),
      ),
      -1,
      true,
    );
  }, [state, still, scale, rotation]);

  const animatedStyle = useAnimatedStyle(() => ({
    transform: [{ scale: scale.value }, { rotate: `${rotation.value}deg` }],
  }));

  // Glow room: draw in an area twice the orb's size, centered, with negative margins
  // so the layout still sees only the orb's size and glow is never clipped.
  const boxSize = size * 2;
  const center = boxSize / 2;
  const radius = size / 2;
  const idPrefix = `orb-${state}-${size}`;

  return (
    <View
      testID={testID ?? `orb-${state}`}
      accessible={!!label}
      accessibilityLabel={label}
      accessibilityRole={label ? "image" : undefined}
      style={{
        width: size,
        height: size,
        alignItems: "center",
        justifyContent: "center",
      }}
      pointerEvents="none"
    >
      <Animated.View
        style={[
          {
            width: boxSize,
            height: boxSize,
            margin: -size / 2,
            alignItems: "center",
            justifyContent: "center",
          },
          animatedStyle,
        ]}
      >
        <Svg width={boxSize} height={boxSize} viewBox={`0 0 ${boxSize} ${boxSize}`}>
          <Defs>
            {/* Glow gradient: body color at state glow strength, fading to transparent */}
            <RadialGradient
              id={`${idPrefix}-glow`}
              cx="50%"
              cy="50%"
              r="50%"
              fx="50%"
              fy="50%"
            >
              <Stop offset="0%" stopColor={colorB} stopOpacity={glow.opacity} />
              <Stop offset="45%" stopColor={colorB} stopOpacity={glow.opacity * 0.7} />
              <Stop offset="75%" stopColor={colorB} stopOpacity={glow.opacity * 0.25} />
              <Stop offset="100%" stopColor={colorB} stopOpacity={0} />
            </RadialGradient>

            {/* Body gradient: highlight (34%/30%), body, edge colors */}
            <RadialGradient
              id={`${idPrefix}-body`}
              cx="50%"
              cy="50%"
              r="50%"
              fx="34%"
              fy="30%"
            >
              <Stop offset="0%" stopColor={colorA} />
              <Stop offset="46%" stopColor={colorB} />
              <Stop offset="100%" stopColor={colorC} />
            </RadialGradient>

            {/* Top specular highlight gradient */}
            <RadialGradient
              id={`${idPrefix}-highlight`}
              cx="34%"
              cy="30%"
              r="25%"
              fx="34%"
              fy="30%"
            >
              <Stop offset="0%" stopColor={white} stopOpacity={0.4} />
              <Stop offset="100%" stopColor={white} stopOpacity={0} />
            </RadialGradient>
          </Defs>

          {/* 1. Outer Glow */}
          <Circle cx={center} cy={center} r={size * 0.95} fill={`url(#${idPrefix}-glow)`} />

          {/* 2. Orb Body */}
          <Circle cx={center} cy={center} r={radius} fill={`url(#${idPrefix}-body)`} />

          {/* 3. White Specular Highlight */}
          <Circle cx={center} cy={center} r={radius} fill={`url(#${idPrefix}-highlight)`} />
        </Svg>
      </Animated.View>
    </View>
  );
}

import { useRef } from "react";
import { View } from "react-native";
import Svg, { Defs, LinearGradient, Rect, Stop } from "react-native-svg";

import { color, radius, space } from "./theme";

/** A slider with no native dependency. It reports while the thumb moves and again when it is let
 * go (`onDone`, the one to send). VoiceOver steps it up and down. */
export function Slider({ label, value, min, max, step, nudge, unit, gradient, onChange, onDone }: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  nudge: number;
  unit: string;
  gradient?: readonly string[];
  onChange: (n: number) => void;
  onDone: (n: number) => void;
}) {
  const width = useRef(1);
  const fit = (n: number) => Math.max(min, Math.min(max, Math.round((n - min) / step) * step + min));
  const at = (x: number) => fit(min + (x / width.current) * (max - min));
  const part = (value - min) / (max - min);
  return (
    <View
      accessible
      accessibilityRole="adjustable"
      accessibilityLabel={label}
      accessibilityValue={{ min, max, now: value, text: `${value}${unit}` }}
      accessibilityActions={[{ name: "increment" }, { name: "decrement" }]}
      onAccessibilityAction={(e) => {
        const next = fit(value + (e.nativeEvent.actionName === "increment" ? nudge : -nudge));
        onChange(next);
        onDone(next);
      }}
      onLayout={(e) => (width.current = e.nativeEvent.layout.width)}
      onStartShouldSetResponder={() => true}
      onMoveShouldSetResponder={() => true}
      onResponderTerminationRequest={() => false}
      onResponderGrant={(e) => onChange(at(e.nativeEvent.locationX))}
      onResponderMove={(e) => onChange(at(e.nativeEvent.locationX))}
      onResponderRelease={(e) => onDone(at(e.nativeEvent.locationX))}
      style={{ minHeight: 44, justifyContent: "center" }}
    >
      {/* no touches on the drawing, so locationX is measured from the slider itself */}
      <View pointerEvents="none" style={{ height: space[3], borderRadius: radius.full, backgroundColor: color.surface.elevated, overflow: "hidden" }}>
        {gradient ? (
          <Svg width="100%" height="100%">
            <Defs>
              <LinearGradient id="track" x1="0" y1="0" x2="1" y2="0">
                {gradient.map((c, i) => (
                  <Stop key={c} offset={i / (gradient.length - 1)} stopColor={c} />
                ))}
              </LinearGradient>
            </Defs>
            <Rect width="100%" height="100%" fill="url(#track)" />
          </Svg>
        ) : (
          <View style={{ width: `${part * 100}%`, height: "100%", backgroundColor: color.accent.primary }} />
        )}
      </View>
      <View pointerEvents="none" style={{ position: "absolute", left: `${part * 100}%`, marginLeft: -space[3], width: space[6], height: space[6], borderRadius: radius.full, backgroundColor: color.text.primary }} />
    </View>
  );
}

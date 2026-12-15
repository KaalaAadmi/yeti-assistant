"use dom";
// The orb, drawn as the design's CSS in a DOM component. thinking-orbs can't take our colours:
// it is monochrome with nine fixed states, so it can't show the design's per-state palette.
import { motion, orbGlow, orbStates, type OrbState } from "@yeti/design-tokens";

export type OrbProps = { state: OrbState; size: number; still: boolean; dom?: import("expo/dom").DOMProps };

const SECOND = 1000;
const css = `
@keyframes breathe { 0%,100% { transform: scale(1); filter: brightness(1) } 50% { transform: scale(1.06); filter: brightness(1.12) } }
@keyframes swirl { 0% { transform: rotate(0) scale(1) } 50% { transform: rotate(180deg) scale(1.05) } 100% { transform: rotate(360deg) scale(1) } }
@keyframes pop { from { transform: scale(.6) } to { transform: scale(1) } }
html, body { margin: 0; background: transparent; overflow: hidden }
`;

const animation = (state: OrbState): string => {
  if (state === "failed") return "none";
  if (state === "tools") return `swirl ${motion.orbSwirlMs / SECOND}s linear infinite`;
  if (state === "done") return `pop ${motion.emphasisMs / SECOND}s cubic-bezier(.2,.8,.2,1.4) 1 both`;
  const ms = state === "idle" ? motion.idleBreatheMs : motion.orbBreatheMs;
  return `breathe ${ms / SECOND}s ease-in-out infinite`;
};

export default function OrbDom({ state, size, still }: OrbProps) {
  const [a, b, c] = orbStates[state];
  const glow = orbGlow[state];
  return (
    <>
      <style>{css}</style>
      <div style={{ position: "fixed", inset: 0, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div
          style={{
            width: size,
            height: size,
            borderRadius: "50%",
            background: `radial-gradient(circle at 34% 30%, ${a} 0%, ${b} 46%, ${c} 100%)`,
            boxShadow: `0 0 ${glow.blur}px ${glow.color}`,
            animation: still ? "none" : animation(state),
          }}
        />
      </div>
    </>
  );
}

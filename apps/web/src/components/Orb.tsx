// Reference CSS: docs/design/ios-source/*.dc.html (.orb, .o-*) and DESIGN.md section 4. The colours, glow and times
// are tokens.css variables; the stylesheet holds the rules. The phone draws the same orb in apps/mobile/src/Orb.tsx.
export type OrbState = "idle" | "thinking" | "tools" | "writing" | "waiting" | "done" | "failed" | "private";

export function Orb({ state, size = 32, label }: { state: OrbState; size?: number; label?: string }) {
  return (
    <span
      className={`orb o-${state}`}
      style={{ "--orb-size": `${size}px` } as React.CSSProperties}
      {...(label ? { role: "img", "aria-label": label } : { "aria-hidden": true })}
    />
  );
}

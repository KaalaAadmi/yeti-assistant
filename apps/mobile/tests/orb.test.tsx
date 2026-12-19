import { render } from "@testing-library/react-native";
import { orbGlow, orbStates, type OrbState } from "@yeti/design-tokens";
import { View } from "react-native";
import { withRepeat } from "react-native-reanimated";

import { Orb } from "../src/Orb";

type Json = { type?: string; props?: Record<string, unknown>; children?: unknown } | Json[] | string | null;
type Stop = { color: string; alpha: number };
/** The gradients the Orb drew, by name. react-native-svg hands stops to native as [offset, ARGB int, ...]. */
const gradients = (n: Json, out: Record<string, Stop[]> = {}): Record<string, Stop[]> => {
  if (!n || typeof n === "string") return out;
  if (Array.isArray(n)) return n.forEach((c) => gradients(c, out)), out;
  const p = n.props ?? {};
  if (typeof p.name === "string" && Array.isArray(p.gradient)) {
    const flat = p.gradient as number[];
    const stops: Stop[] = [];
    for (let i = 1; i < flat.length; i += 2) {
      const argb = flat[i] >>> 0;
      stops.push({ color: "#" + (argb & 0xffffff).toString(16).padStart(6, "0").toUpperCase(), alpha: (argb >>> 24) / 255 });
    }
    out[p.name.split("-").pop() as string] = stops;
  }
  (n.children as Json[] | null | undefined)?.forEach((c) => gradients(c, out));
  return out;
};

const STATES: OrbState[] = ["idle", "thinking", "tools", "writing", "waiting", "done", "failed", "private"];

describe("Orb", () => {
  it.each(STATES)("renders state %s using token colours", async (state) => {
    const [a, b, c] = orbStates[state];
    expect(a).toBeDefined();
    expect(b).toBeDefined();
    expect(c).toBeDefined();

    const { getByTestId } = await render(<Orb state={state} size={48} label={`Orb ${state}`} />);
    expect(getByTestId(`orb-${state}`)).toBeTruthy();
  });

  it.each(STATES)("state %s draws its body and glow from the token colours", async (state) => {
    const { toJSON } = await render(<Orb state={state} size={48} />);
    const g = gradients(toJSON() as Json);
    const [a, b, c] = orbStates[state];
    // Mutation: swap two colours in Orb's body gradient, or use another state's glow strength.
    expect(g.body.map((s) => s.color)).toEqual([a, b, c].map((x) => x.toUpperCase()));
    expect(new Set(g.glow.map((s) => s.color))).toEqual(new Set([b.toUpperCase()]));
    expect(g.glow[0].alpha).toBeCloseTo(orbGlow[state].opacity, 1);
    expect(g.glow[g.glow.length - 1].alpha).toBe(0);
  });

  it("moves in every state that moves, and stands still with Reduce Motion on", async () => {
    // Mutation: drop `still ||` from Orb's effect. The second half then fails.
    const moving: OrbState[] = ["idle", "thinking", "tools", "writing", "waiting", "private"];
    for (const state of moving) {
      (withRepeat as jest.Mock).mockClear();
      await render(<Orb state={state} size={32} />);
      expect(withRepeat).toHaveBeenCalled();
    }
    (global as { __reduceMotion?: boolean }).__reduceMotion = true;
    try {
      for (const state of STATES) {
        (withRepeat as jest.Mock).mockClear();
        await render(<Orb state={state} size={32} />);
        expect(withRepeat).not.toHaveBeenCalled();
      }
    } finally {
      (global as { __reduceMotion?: boolean }).__reduceMotion = false;
    }
  });

  it("renders 10 orbs on one screen cleanly", async () => {
    const { getByTestId } = await render(
      <View>
        {Array.from({ length: 10 }).map((_, i) => (
          <Orb key={i} state={STATES[i % STATES.length]} size={32} testID={`multi-orb-${i}`} />
        ))}
      </View>,
    );
    for (let i = 0; i < 10; i++) {
      expect(getByTestId(`multi-orb-${i}`)).toBeTruthy();
    }
  });
});

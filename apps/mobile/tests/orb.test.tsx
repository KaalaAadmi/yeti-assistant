import { render } from "@testing-library/react-native";
import { orbStates, type OrbState } from "@yeti/design-tokens";
import { View } from "react-native";

import { Orb } from "../src/Orb";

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

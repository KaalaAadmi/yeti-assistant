import { describe, expect, test } from "vitest";

import { detailsOf, deviceOf, verbOf } from "./approvalWords";

const FRONT_DOOR = { server: "home-assistant", tool: "intent__HassTurnOn", input: { name: "front door" } };
const DOOR_LOCK = { ...FRONT_DOOR, device: "front door lock" };

describe("an approval in plain words", () => {
  test("the front door request is a device and a verb, with no server or tool in them", () => {
    expect(deviceOf(FRONT_DOOR)).toBe("Front door");
    expect(verbOf("Lock front door", FRONT_DOOR)).toBe("Lock");
    for (const word of [deviceOf(FRONT_DOOR)!, verbOf("Lock front door", FRONT_DOOR)])
      expect(word).not.toMatch(/home-assistant|HassTurnOn|intent__/);
  });

  test("core's own device words win, and the verb still comes from the name asked for", () => {
    expect(deviceOf(DOOR_LOCK)).toBe("Front door lock");
    expect(verbOf("Lock front door", DOOR_LOCK)).toBe("Lock");
  });

  test("a leading 'the' goes with the device", () => {
    expect(verbOf("Lock the front door", FRONT_DOOR)).toBe("Lock");
  });

  test("the 'YETI chose this' note is not part of the verb", () => {
    const summary = "Lock front door (YETI chose this after reading a tool result; it may not be what the person asked)";
    expect(verbOf(summary, FRONT_DOOR)).toBe("Lock");
  });

  test("with no device in the action the whole summary is the verb", () => {
    expect(deviceOf(null)).toBeNull();
    expect(verbOf("Use a new iPhone for approvals?", null)).toBe("Use a new iPhone for approvals?");
  });

  test("the technical lines are kept for Details", () => {
    expect(detailsOf(FRONT_DOOR)).toEqual(["Server: home-assistant", "Tool: intent__HassTurnOn", '{\n  "name": "front door"\n}']);
    expect(detailsOf(null)).toEqual([]);
  });
});

import { readFileSync } from "node:fs";

import { SIGNED_BY_WEB, detailsOf, deviceOf, verbOf } from "./approvalWords";

const FRONT_DOOR = { server: "home-assistant", tool: "intent__HassTurnOn", input: { name: "front door" } };

test("the front door request is a device and a verb", () => {
  expect(deviceOf(FRONT_DOOR)).toBe("Front door");
  expect(verbOf("Lock front door", FRONT_DOOR)).toBe("Lock");
  expect(detailsOf(FRONT_DOOR)[0]).toBe("Server: home-assistant");
  expect(SIGNED_BY_WEB).toBe("Signed by: This browser · Passkey");
});

test("core's own device words win, and the verb still comes from the name asked for", () => {
  const lock = { ...FRONT_DOOR, device: "front door lock" };
  expect(deviceOf(lock)).toBe("Front door lock");
  expect(verbOf("Lock front door", lock)).toBe("Lock");
});

test("this copy is the phone's copy, apart from its header comment", () => {
  const body = (path: string) => {
    const text = readFileSync(new URL(path, import.meta.url), "utf8");
    return text.slice(text.indexOf("export type StoredAction"));
  };
  expect(body("./approvalWords.ts")).toBe(body("../../../packages/api-client/src/approvalWords.ts"));
});

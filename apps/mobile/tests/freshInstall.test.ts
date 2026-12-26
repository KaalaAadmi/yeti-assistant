import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const actual = jest.requireActual<typeof import("../src/freshInstall")>("../src/freshInstall");

const sources = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? sources(join(dir, e.name)) : [readFileSync(join(dir, e.name), "utf8")]));

test("every name the app keeps in the Keychain is on the list a new install clears", () => {
  const named = new Set(["app", "src"].flatMap((d) => sources(join(__dirname, "..", d))).flatMap((s) => [...s.matchAll(/"(yeti\.[a-z.-]+)"/g)].map((m) => m[1])));
  expect([...actual.KEYCHAIN].sort()).toEqual([...named].sort());
});

// Jest can't run Swift, so the rule is held by reading it.
test("iOS reports a key it couldn't delete; only 'not found' counts as done", () => {
  const swift = readFileSync(join(__dirname, "../modules/device-key/ios/DeviceKeyModule.swift"), "utf8");
  expect(swift.match(/SecItemDelete/g)).toHaveLength(1); // one place deletes, and both callers go through it
  expect(swift).toContain("guard status == errSecSuccess || status == errSecItemNotFound else { throw KeyFailed");
  expect(swift.match(/try wipe\(label\)/g)).toHaveLength(2); // createKey and deleteKey
});

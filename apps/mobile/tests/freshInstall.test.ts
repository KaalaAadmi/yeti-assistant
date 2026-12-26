import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

const actual = jest.requireActual<typeof import("../src/freshInstall")>("../src/freshInstall");

const sources = (dir: string): string[] =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? sources(join(dir, e.name)) : [readFileSync(join(dir, e.name), "utf8")]));

test("every name the app keeps in the Keychain is on the list a new install clears", () => {
  const named = new Set(["app", "src"].flatMap((d) => sources(join(__dirname, "..", d))).flatMap((s) => [...s.matchAll(/"(yeti\.[a-z.-]+)"/g)].map((m) => m[1])));
  expect([...actual.KEYCHAIN].sort()).toEqual([...named].sort());
});

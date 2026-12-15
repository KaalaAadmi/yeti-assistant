// B0.1: no screen may hold a raw hex colour. Colours come from @yeti/design-tokens through src/theme.ts.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const ROOT = join(__dirname, "..");
const SKIP = new Set(["node_modules", "ios", "android", ".expo", "tests", "assets"]);
const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b/;
const RGBA = /\brgba?\(/;
// A number written straight into a font size or an animation time. theme.ts is where tokens become styles.
const SIZE = /\b(?:fontSize|lineHeight|animationDuration)\s*:\s*\d/;
const TIME = /\.(?:duration|delay)\(\s*\d/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (SKIP.has(name)) return [];
    if (statSync(p).isDirectory()) return files(p);
    return /\.(ts|tsx)$/.test(name) ? [p] : [];
  });
}

const scanned = files(ROOT);

test("it scans the app's own code", () => {
  expect(scanned.some((f) => f.endsWith("app/(app)/chat.tsx"))).toBe(true);
  expect(scanned.some((f) => f.endsWith("src/theme.ts"))).toBe(true);
});

test("no raw hex, rgba, font size or duration in apps/mobile", () => {
  const found = scanned.flatMap((f) =>
    readFileSync(f, "utf8")
      .split("\n")
      .flatMap((line, i) => ([HEX, RGBA, SIZE, TIME].some((r) => r.test(line)) && !f.endsWith("src/theme.ts") ? [`${f.replace(ROOT + "/", "")}:${i + 1}: ${line.trim()}`] : [])),
  );
  expect(found).toEqual([]);
});

test("the detector would catch a raw hex", () => {
  expect(HEX.test('color: "#C2185B"')).toBe(true);
  expect(HEX.test("issue #12 of")).toBe(false);
  expect(RGBA.test("rgba(0,0,0,.5)")).toBe(true);
  expect(SIZE.test("fontSize: 14")).toBe(true);
  expect(SIZE.test("fontSize: type.phone.caption[0]")).toBe(false);
  expect(TIME.test("FadeIn.duration(200)")).toBe(true);
  expect(TIME.test("FadeIn.duration(motion.quickMs)")).toBe(false);
});

// The same rule as apps/mobile/tests/no-raw-values.test.ts: colours, type sizes and times come from
// @yeti/design-tokens (tokens.css on the web). A raw value in the app's own code or stylesheet fails here.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";


const ROOT = join(process.cwd(), "src") + "/"; // vitest runs from apps/web
const HEX = /#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})\b/;
const RGBA = /\brgba?\(/;
const SIZE = /(?:\bfontSize|\blineHeight|\banimationDuration|font-size|line-height)\s*:\s*\d/;
// 220ms, .3s, 1.6s written straight into CSS. var(--motion-standard) is fine.
const TIME = /(?:^|[\s:(,])\d*\.?\d+m?s\b/;
const SKIP = /(\.test\.tsx?|schema\.d\.ts)$/;

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return files(p);
    return /\.(ts|tsx|css)$/.test(name) && !SKIP.test(name) ? [p] : [];
  });
}

const scanned = files(ROOT);
const isCss = (f: string) => f.endsWith(".css");

test("it scans the app's own code and its stylesheet", () => {
  expect(scanned.some((f) => f.endsWith("components/Shell.tsx"))).toBe(true);
  expect(scanned.some((f) => f.endsWith("app/globals.css"))).toBe(true);
});

test("no raw hex, rgba, font size or duration in apps/web", () => {
  const found = scanned.flatMap((f) =>
    readFileSync(f, "utf8")
      .split("\n")
      .flatMap((line, i) => {
        const rules = isCss(f) ? [HEX, RGBA, SIZE, TIME] : [HEX, RGBA, SIZE];
        return rules.some((r) => r.test(line)) ? [`${f.replace(ROOT, "")}:${i + 1}: ${line.trim()}`] : [];
      }),
  );
  expect(found).toEqual([]);
});

test("the detector would catch a raw value", () => {
  expect(HEX.test("color: #C2185B")).toBe(true);
  expect(HEX.test("issue #12 of")).toBe(false);
  expect(RGBA.test("rgba(0,0,0,.5)")).toBe(true);
  expect(SIZE.test("font-size: 14px")).toBe(true);
  expect(SIZE.test("font-size: var(--type-web-body-size)")).toBe(false);
  expect(TIME.test("transition: opacity 220ms")).toBe(true);
  expect(TIME.test("animation: pop .32s")).toBe(true);
  expect(TIME.test("transition: opacity var(--motion-standard)")).toBe(false);
});

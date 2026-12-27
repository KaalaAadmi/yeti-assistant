// @vitest-environment node
import { NextRequest } from "next/server";


const CORE = "http://127.0.0.1:8000";

// core's address is read when the module loads, so each case loads it afresh with its own settings
async function headers(env: Record<string, string>, path = "/auth") {
  for (const [key, value] of Object.entries(env)) vi.stubEnv(key, value);
  vi.resetModules();
  const { proxy } = await import("./proxy");
  return proxy(new NextRequest(`http://localhost:3000${path}`)).headers;
}
const policy = (h: Headers) =>
  Object.fromEntries(h.get("content-security-policy")!.split(";").map((d) => d.trim().split(" ")).map(([name, ...values]) => [name, values]));

afterEach(() => (vi.unstubAllEnvs(), vi.unstubAllGlobals()));

const ISSUER = "https://auth.test/application/o/yeti/";

test("the production policy is exactly this, and loosening it fails here", async () => {
  const got = await headers({ NODE_ENV: "production", OIDC_ISSUER_URL: ISSUER });
  const nonce = /'nonce-([^']+)'/.exec(got.get("content-security-policy")!)![1];
  expect(policy(got)).toEqual({
    "default-src": ["'self'"],
    "script-src": ["'self'", `'nonce-${nonce}'`, "'strict-dynamic'"],
    "style-src": ["'self'", `'nonce-${nonce}'`],
    "img-src": ["'self'", "data:", "blob:"],
    "media-src": ["blob:"],
    "font-src": ["'self'"],
    "connect-src": ["'self'", "https://auth.test"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
  });
  expect(policy(got)["img-src"]).not.toContain("https:"); // one injected script could send data out
  expect(got.get("referrer-policy")).toBe("no-referrer");
});

test("a build told where core is allows that address too", async () => {
  const got = policy(await headers({ NODE_ENV: "production", NEXT_PUBLIC_YETI_CORE_URL: CORE }));
  expect(got["connect-src"]).toEqual([CORE, "ws://127.0.0.1:8000"]);
  expect(got["img-src"]).toEqual(["'self'", CORE, "data:", "blob:"]);
});

test("each request gets its own nonce", async () => {
  const first = await headers({ NODE_ENV: "production" });
  expect((await headers({ NODE_ENV: "production" })).get("content-security-policy")).not.toBe(first.get("content-security-policy"));
});

test("only the development server may eval and talk to itself (React's debugging, hot reload)", async () => {
  const got = policy(await headers({ NODE_ENV: "development" }));
  expect(got["script-src"]).toContain("'unsafe-eval'");
  expect(got["connect-src"]).toContain("'self'");
  expect(got["script-src"]).not.toContain("'unsafe-inline'");
});

test("in production the browser calls core on the page's own origin, built into nothing", async () => {
  vi.stubEnv("NODE_ENV", "production");
  vi.stubGlobal("window", { location: { origin: "https://yeti.house.test" } });
  vi.resetModules();
  expect((await import("./api/core")).CORE_URL).toBe("https://yeti.house.test");
});

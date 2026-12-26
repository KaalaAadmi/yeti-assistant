// @vitest-environment node
import { NextRequest } from "next/server";

import { proxy } from "./proxy";

const CORE = "http://127.0.0.1:8000";

function headers(env: Record<string, string>, path = "/auth") {
  for (const [key, value] of Object.entries(env)) vi.stubEnv(key, value);
  return proxy(new NextRequest(`http://localhost:3000${path}`)).headers;
}
const policy = (h: Headers) =>
  Object.fromEntries(h.get("content-security-policy")!.split(";").map((d) => d.trim().split(" ")).map(([name, ...values]) => [name, values]));

afterEach(() => vi.unstubAllEnvs());

test("the production policy is exactly this, and loosening it fails here", () => {
  const got = headers({ NODE_ENV: "production", OIDC_ISSUER_URL: "https://auth.test/application/o/yeti/" });
  const nonce = /'nonce-([^']+)'/.exec(got.get("content-security-policy")!)![1];
  expect(policy(got)).toEqual({
    "default-src": ["'self'"],
    "script-src": ["'self'", `'nonce-${nonce}'`, "'strict-dynamic'"],
    "style-src": ["'self'", `'nonce-${nonce}'`],
    "img-src": ["'self'", CORE, "data:", "blob:"],
    "media-src": ["blob:"],
    "font-src": ["'self'"],
    "connect-src": [CORE, "ws://127.0.0.1:8000", "https://auth.test"],
    "object-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
  });
  expect(policy(got)["img-src"]).not.toContain("https:"); // one injected script could send data out
  expect(got.get("referrer-policy")).toBe("no-referrer");
});

test("each request gets its own nonce, and with no issuer only core is reachable", () => {
  const first = headers({ NODE_ENV: "production", OIDC_ISSUER_URL: "" });
  expect(policy(first)["connect-src"]).toEqual([CORE, "ws://127.0.0.1:8000"]);
  expect(headers({ NODE_ENV: "production" }).get("content-security-policy")).not.toBe(first.get("content-security-policy"));
});

test("only the development server may eval and talk to itself (React's debugging, hot reload)", () => {
  const got = policy(headers({ NODE_ENV: "development" }));
  expect(got["script-src"]).toContain("'unsafe-eval'");
  expect(got["connect-src"]).toContain("'self'");
  expect(got["script-src"]).not.toContain("'unsafe-inline'");
});

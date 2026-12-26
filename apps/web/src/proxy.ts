// The content security policy (Q87): a refresh token sits in this tab's storage, so nothing but the
// app's own scripts may run, and they may talk to core and the sign-in server only.
import { type NextRequest, NextResponse } from "next/server";

import { CORE_URL } from "@/api/core";

function originOf(url: string | undefined): string[] {
  return url ? [new URL(url).origin] : [];
}

export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  const dev = process.env.NODE_ENV === "development";
  const core = originOf(CORE_URL);
  const connect = [
    ...(dev || !core.length ? ["'self'"] : []), // no address built in: core is this origin
    ...core,
    ...core.map((o) => o.replace(/^http/, "ws")),
    ...originOf(process.env.OIDC_ISSUER_URL), // read when the server runs, not when it's built
  ];
  const policy = [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${dev ? " 'unsafe-eval'" : ""}`,
    // the development server injects styles with no nonce
    `style-src 'self' ${dev ? "'unsafe-inline'" : `'nonce-${nonce}'`}`,
    `img-src ${["'self'", ...core, "data:", "blob:"].join(" ")}`, // posters come through core too
    "media-src blob:",
    "font-src 'self'",
    `connect-src ${connect.join(" ")}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");

  const headers = new Headers(request.headers);
  headers.set("content-security-policy", policy); // Next reads the nonce from here
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("content-security-policy", policy);
  response.headers.set("referrer-policy", "no-referrer");
  return response;
}

export const config = { matcher: ["/((?!_next/static|favicon.ico).*)"] };

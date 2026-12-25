import type { Body } from "@yeti/api-client";
// A fake core: answers the routes the app calls. No network. Each test sets what it needs.
import type { components } from "@yeti/api-client";

type S = components["schemas"];
export type Route = (url: URL, body?: unknown) => Response | Promise<Response>;

const reply = (body: unknown, status: number) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
/** Only core's own shapes: a made-up field fails `tsc`. */
export const json = (body: NonNullable<Body>, status = 200) => reply(body, status);
export const refusal = (detail: string, status: number) => reply({ detail }, status);

export const USERS: S["DevUser"][] = [
  { id: "1", display_name: "Arnav Bhattacharya", role: "owner" },
  { id: "2", display_name: "Marco", role: "flatmate" },
  { id: "3", display_name: "Jess", role: "guest" },
];

export const me = (over: Partial<S["MeOut"]> = {}): S["MeOut"] => ({
  id: "1", display_name: "Arnav Bhattacharya", role: "owner", personality: "composed", address: "sir", discord_linked: true, ...over,
});

export function fakeCore(routes: Record<string, Route>) {
  const calls: { method: string; path: string; body?: unknown }[] = [];
  const impl = jest.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input));
    const method = (req?.method ?? init?.method ?? "GET").toUpperCase();
    const text = req ? await req.clone().text() : (init?.body as string | undefined);
    // a recording goes up as form data, not as JSON text
    calls.push({ method, path: url.pathname, body: typeof text === "string" ? (text ? JSON.parse(text) : undefined) : text });
    // a dev core, unless the test says otherwise
    const dev = url.pathname === "/v1/auth/config" ? () => json({ dev_login: true, issuer: null, client_id: null }) : undefined;
    let route = routes[`${method} ${url.pathname}`] ?? dev;
    if (!route) {
      const match = Object.keys(routes).find((k) => {
        const [m, p] = k.split(" ");
        if (m !== method) return false;
        if (p.includes(":")) {
          const regex = new RegExp(`^${p.replace(/:[^/]+/g, "[^/]+")}$`);
          return regex.test(url.pathname);
        }
        return false;
      });
      if (match) route = routes[match];
    }
    if (!route) return refusal("not found", 404);
    return route(url, calls[calls.length - 1].body);
  });
  return { impl: impl as unknown as typeof fetch, calls, fn: impl };
}

/** A body that arrives in the given pieces, so a test can split an event anywhere. */
export function sse(...chunks: string[]) {
  return new Response(
    new ReadableStream<Uint8Array>({
      start(c) {
        for (const x of chunks) c.enqueue(new TextEncoder().encode(x));
        c.close();
      },
    }),
    { status: 200, headers: { "Content-Type": "text/event-stream" } },
  );
}

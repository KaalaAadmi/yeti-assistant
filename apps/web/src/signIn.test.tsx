// Sign-in with the house account, through oidc-client-ts: the issuer is faked at the HTTP level and
// core judges each token by its audience, expiry and signature. A redirect reloads the page, so each
// visit gets fresh modules; only the tab's storage carries over.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentType } from "react";

const nav = { replaced: [] as string[] };

const CORE = "http://127.0.0.1:8000";
const ISSUER = "https://auth.test/application/o/yeti/";
const b64 = (o: object) => btoa(JSON.stringify(o)).replace(/=+$/, "").replace(/\+/g, "-").replace(/\//g, "_");
const unb64 = (t: string) => JSON.parse(atob(t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
const now = () => Math.floor(Date.now() / 1000);
const reply = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });

const BAD = { "wrong audience": { aud: "another-app" }, expired: { exp: 100 }, tampered: { sig: "not-ours" } };

type Call = { method: string; url: string; path: string; auth: string | null; dev: string | null; body: string };
type Route = (c: Call) => Response;

function world(over: { access?: object; idNonce?: string; routes?: Record<string, Route>; account?: string; devLogin?: boolean } = {}) {
  const calls: Call[] = [];
  const spent = new Set<string>();
  const w = { sub: "arnav", nonce: "", n: 0, refuse: false, calls, spent, authorize: null as URL | null };
  const answer = () => {
    w.n += 1;
    return reply({
      access_token: `h.${b64({ aud: "yeti", exp: now() + 600, sig: "ours", sub: w.sub, n: w.n, ...over.access })}.s`,
      refresh_token: `r${w.n}`,
      id_token: `${b64({ alg: "RS256" })}.${b64({ iss: ISSUER, aud: "yeti", sub: w.sub, exp: now() + 600, iat: now(), auth_time: now(), nonce: over.idNonce ?? w.nonce })}.s`,
      expires_in: 600,
      token_type: "Bearer",
    });
  };
  const signed = (route: Route): Route => (c) => {
    const bearer = c.auth?.slice(7) ?? "";
    const claims = bearer ? unb64(bearer) : null;
    if (!claims || claims.aud !== "yeti" || claims.exp < now() || claims.sig !== "ours" || spent.has(bearer)) return reply({ detail: "Sign in first" }, 401);
    if (over.account) return reply({ detail: "no" }, 401, { "X-YETI-Account": over.account });
    return route(c);
  };
  const routes: Record<string, Route> = {
    "GET /v1/auth/config": () => reply({ dev_login: !!over.devLogin, issuer: ISSUER, client_id: "yeti" }),
    "GET /application/o/yeti/.well-known/openid-configuration": () =>
      reply({ issuer: ISSUER, authorization_endpoint: `${ISSUER}authorize`, token_endpoint: `${ISSUER}token`, revocation_endpoint: `${ISSUER}revoke` }),
    "POST /application/o/yeti/token": (c) => (w.refuse && c.body.includes("grant_type=refresh_token") ? reply({ error: "invalid_grant" }, 400) : answer()),
    "POST /application/o/yeti/revoke": () => reply({}),
    "GET /v1/me": signed(() => reply({ id: "1", display_name: "Arnav", role: "owner", personality: "composed", address: null, discord_linked: false, via_tailscale: true })),
    "GET /v1/devices": signed(() => reply([])),
    "GET /v1/passkeys": signed(() => reply({ count: 1, items: [{ id: "k1", status: "active", created_at: "2026-12-01T10:00:00Z" }] })),
    "GET /v1/approvals": signed(() => reply([])),
    "GET /v1/discord/link-requests": signed(() => reply([])),
    "GET /v1/conversations": signed(() => reply([])),
    ...Object.fromEntries(Object.entries(over.routes ?? {}).map(([k, r]) => [k, signed(r)])),
  };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const url = new URL(request.url);
    const call = { method: request.method, url: request.url, path: url.pathname, auth: request.headers.get("authorization"), dev: request.headers.get("x-dev-user"), body: await request.clone().text() };
    calls.push(call);
    return (routes[`${call.method} ${call.path}`] ?? (() => reply([], url.pathname.startsWith("/v1/") ? 200 : 404)))(call);
  });
  return w;
}
type World = ReturnType<typeof world>;

const at = (w: World, path: string) => w.calls.filter((c) => c.path.endsWith(path));
const refreshes = (w: World) => at(w, "/token").filter((c) => c.body.includes("grant_type=refresh_token"));
const stored = () => JSON.parse(window.sessionStorage.getItem("yeti.session") ?? "null");

function browser(url: string) {
  const u = new URL(url, "http://localhost:3000");
  window.history.replaceState(null, "", u.pathname + u.search + u.hash);
}

/** Opens a page the way a load does: fresh modules, the same tab storage. */
async function visit<T extends ComponentType>(page: () => Promise<{ default: T } | { Shell: T }>, url = "/") {
  cleanup();
  vi.resetModules();
  browser(url);
  const module = await page();
  const Page = ("default" in module ? module.default : module.Shell) as ComponentType;
  render(<Page />);
}
const shell = () => import("@/components/Shell");
const authPage = () => import("@/app/auth/page");

let leaving: string[];
beforeEach(() => {
  window.sessionStorage.clear();
  window.localStorage.clear();
  nav.replaced = [];
  leaving = [];
  const real = window.location;
  // jsdom's `assign` can't be replaced on the real object, so the page sees a copy that reads through
  const copy = { assign: (to: string) => void leaving.push(to), replace: (to: string) => void nav.replaced.push(to) };
  for (const key of ["href", "origin", "pathname", "search", "hash"] as const) Object.defineProperty(copy, key, { get: () => real[key], set: (v) => Reflect.set(real, key, v) });
  vi.stubGlobal("location", copy);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

/** From wherever the sign-in was asked for, through the issuer, to the callback. */
async function throughIssuer(w: World) {
  await waitFor(() => expect(leaving).toHaveLength(1));
  const to = new URL(leaving.pop()!);
  w.authorize = to;
  w.nonce = to.searchParams.get("nonce")!;
  nav.replaced = [];
  await visit(authPage, `/auth?code=c&state=${to.searchParams.get("state")}`);
}
async function signIn(w: World) {
  await visit(shell);
  await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
  await throughIssuer(w);
}

test("signs in with PKCE and keeps only the refresh token, in this tab", async () => {
  const w = world();
  await signIn(w);
  await waitFor(() => expect(nav.replaced).toEqual(["/"]));
  const q = w.authorize!.searchParams;
  expect([q.get("code_challenge_method"), q.get("redirect_uri"), !!q.get("state"), !!q.get("nonce")]).toEqual(["S256", "http://localhost:3000/auth", true, true]);
  expect(q.get("scope")).toContain("offline_access");
  expect(at(w, "/token")[0].body).toContain("code_verifier=");
  expect(stored()).toMatchObject({ refresh: "r1", sub: "arnav" });
  expect(Object.keys(stored()).sort()).toEqual(["authTime", "refresh", "sub"]);
  expect(JSON.stringify({ ...window.sessionStorage })).not.toContain("h.");
  expect(window.localStorage.length).toBe(0);
  expect(document.cookie).toBe("");

  await visit(shell);
  await screen.findByLabelText("Message");
  expect(refreshes(w)).toHaveLength(1); // the access token was only in memory
  const me = at(w, "/v1/me").at(-1)!;
  expect([me.auth?.startsWith("Bearer "), me.dev]).toEqual([true, null]);
});

test.each(Object.keys(BAD))("a %s token leaves the browser signed out, not stuck", async (kind) => {
  const w = world({ access: BAD[kind as keyof typeof BAD] });
  await signIn(w);
  await waitFor(() => expect(nav.replaced).toEqual(["/"]));
  await visit(shell);
  await screen.findByRole("button", { name: "Sign in" });
  await waitFor(() => expect(stored()).toBeNull());
  expect(at(w, "/revoke")).not.toHaveLength(0);
});

test("an ID token made for another sign-in is refused and nothing is kept", async () => {
  const w = world({ idNonce: "someone-elses" });
  await signIn(w);
  await screen.findByRole("alert");
  expect(stored()).toBeNull();
});

test("a callback this tab didn't start signs nobody in", async () => {
  const w = world();
  await visit(authPage, "/auth?code=theirs&state=theirs");
  expect(await screen.findByRole("alert")).toHaveTextContent("Sign-in didn't finish");
  expect(stored()).toBeNull();
  expect(at(w, "/token")).toHaveLength(0);
});

test("an expired access token is refreshed once for many requests and the request tried again", async () => {
  const w = world();
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(shell);
  const { api } = await import("@/api/client");
  await screen.findByLabelText("Message");
  expect(refreshes(w)).toHaveLength(1);
  w.calls.forEach((c) => c.auth && w.spent.add(c.auth.slice(7)));
  const both = await Promise.all([api().GET("/v1/me"), api().GET("/v1/devices")]);
  expect(both.map((r) => r.response.status)).toEqual([200, 200]);
  expect(refreshes(w)).toHaveLength(2);
});

test("a refused (reused) refresh token shows signed out and clears the tab", async () => {
  const w = world();
  w.refuse = true;
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "used", sub: "arnav" }));
  await visit(shell);
  await screen.findByRole("button", { name: "Sign in" });
  expect(screen.getByRole("alert")).toHaveTextContent("Signed out");
  expect(stored()).toBeNull();
  expect(at(w, "/v1/me")).toHaveLength(0);
});

test("sign out revokes, clears the tab and signs nothing after", async () => {
  const w = world();
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(shell);
  await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
  await screen.findByRole("button", { name: "Sign in" });
  expect(await screen.findByText("On a shared computer, sign out of Authentik too.")).toBeInTheDocument();
  expect(stored()).toBeNull();
  await waitFor(() => expect(at(w, "/revoke")).toHaveLength(1));
  const before = w.calls.length;
  const { api } = await import("@/api/client");
  await api().GET("/v1/me");
  expect(w.calls.slice(before).map((c) => c.auth)).toEqual([null]);
  // and the next sign-in asks for the password again, whatever the issuer remembers
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
  await waitFor(() => expect(leaving).toHaveLength(1));
  expect(new URL(leaving[0]).searchParams.get("prompt")).toBe("login");
});

test.each([
  ["unknown", /isn't part of this house/],
  ["removed", /You're moving out/],
])("a %s account is told so", async (account, words) => {
  world({ account });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(shell);
  await screen.findByText(words);
  expect(screen.queryByText(/can't reach/)).toBeNull();
  if (account === "unknown") await waitFor(() => expect(stored()).toBeNull());
  else expect(stored()).not.toBeNull(); // still needed for the export
});

test("a production build shows no dev picker, whatever core says", async () => {
  vi.stubEnv("NODE_ENV", "production");
  const w = world({ devLogin: true });
  window.sessionStorage.setItem("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  await visit(shell);
  await screen.findByRole("button", { name: "Sign in" });
  expect(screen.queryByText(/talking to YETI/)).toBeNull();
  expect(w.calls.filter((c) => c.path.startsWith("/v1/dev") || c.dev)).toEqual([]);
});

test("signing in again as someone else after the redirect drops what the first was doing and revokes theirs", async () => {
  const w = world();
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "old", sub: "arnav" }));
  await visit(shell);
  const { startSignIn } = await import("@/auth");
  w.sub = "marco";
  await startSignIn({ to: "/export" }, true);
  await throughIssuer(w);
  // where it was going, which the tunnel serves; nothing else of what was being done
  await waitFor(() => expect(nav.replaced).toEqual(["/export"]));
  expect(stored().sub).toBe("marco");
  expect(window.sessionStorage.getItem("yeti.invite")).toBeNull();
  expect(at(w, "/revoke").map((c) => c.body).join()).toContain("token=r1"); // the one held before
});

test("removing a passkey with an old sign-in warns for the last one, then signs in again", async () => {
  const w = world({
    routes: {
      "DELETE /v1/passkeys/k1": () => reply({ detail: "Sign in again" }, 400, { "X-YETI-Sign-In-Again": "1" }),
      "GET /v1/location/shares": () => reply({ shared_with: [], could_share_with: [] }),
    },
  });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(shell);
  await userEvent.click(await screen.findByRole("button", { name: "Settings" }));
  await userEvent.click(await screen.findByRole("button", { name: "Remove passkey k1" }));
  expect(screen.getByRole("alert")).toHaveTextContent("your last way to approve");
  expect(at(w, "/v1/passkeys/k1")).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Remove passkey k1" }));
  await waitFor(() => expect(leaving).toHaveLength(1));
  expect(new URL(leaving[0]).searchParams.get("prompt")).toBe("login");
});

const join = () => import("@/app/join/page");

test.each(["That link has already been used.", "That link has expired."])("join signs in first, keeps the invite out of addresses, and says: %s", async (words) => {
  const w = world({ routes: { "POST /v1/join": () => reply({ detail: words }, 400) } });
  await visit(join, "/join#invite-token");
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  await waitFor(() => expect(leaving).toHaveLength(1));
  expect(leaving[0]).not.toContain("invite-token");
  expect(window.location.hash).toBe("");
  await throughIssuer(w);
  await waitFor(() => expect(nav.replaced).toEqual(["/join"]));
  await visit(join, "/join");
  expect(await screen.findByRole("status")).toHaveTextContent(words);
  expect(at(w, "/v1/join")[0].auth).toMatch(/^Bearer /);
  expect(at(w, "/v1/me")).toHaveLength(0);
  await waitFor(() => expect(stored()).toBeNull()); // an account that joined nothing
});

test("a used link opened by someone already signed in leaves them signed in", async () => {
  world({ routes: { "POST /v1/join": () => reply({ detail: "That link has already been used." }, 400) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(join, "/join#t");
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  await screen.findByRole("status");
  expect(stored()).not.toBeNull();
});

test.each(Object.keys(BAD))("join with a %s token ends signed out", async (kind) => {
  world({ access: BAD[kind as keyof typeof BAD], routes: { "POST /v1/join": () => reply({}) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(join, "/join#t");
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  await screen.findByRole("status");
  await waitFor(() => expect(stored()).toBeNull());
});

const exportPage = () => import("@/app/export/page");

test("a removed person downloads their export", async () => {
  const w = world({ routes: { "GET /v1/export": () => reply({ notes: [] }) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  URL.createObjectURL = () => "blob:x";
  URL.revokeObjectURL = () => {};
  await visit(exportPage, "/export");
  await userEvent.click(await screen.findByRole("button", { name: "Download my data" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Done. Your file is downloaded.");
  doneOnThisPage(); // no "open the app": the app refuses someone who was removed
  expect(at(w, "/v1/export")[0].auth).toMatch(/^Bearer /);
});

test.each(Object.keys(BAD))("export with a %s token says signed out and offers to sign in", async (kind) => {
  world({ access: BAD[kind as keyof typeof BAD], routes: { "GET /v1/export": () => reply({}) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(exportPage, "/export");
  await userEvent.click(await screen.findByRole("button", { name: "Download my data" }));
  await screen.findByRole("button", { name: "Sign in" });
  expect(screen.getByRole("status")).toHaveTextContent("Signed out");
  expect(stored()).toBeNull();
});

/** The tunnel serves `/join`, `/auth`, `/connect/google` and `/export`, and answers 404 to `/`. */
function doneOnThisPage() {
  expect(nav.replaced).toEqual([]);
  for (const link of screen.queryAllByRole("link")) expect(link.getAttribute("href")).toMatch(/^yeti:\/\//);
}

const google = () => import("@/app/connect/google/page");
const FINISH = "POST /v1/connect/google/finish";

test("Google's answer is finished with this person's sign-in and taken off the address", async () => {
  const w = world({ routes: { [FINISH]: () => reply(null) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(google, "/connect/google#state=st&code=cd&to=web");
  // nothing is ticked by default: without being told, YETI would read no calendar
  expect(await screen.findByRole("status")).toHaveTextContent("tick the calendars YETI may read");
  doneOnThisPage();
  expect(window.location.hash).toBe("");
  const [sent] = at(w, "/finish");
  expect([JSON.parse(sent.body), sent.auth?.startsWith("Bearer ")]).toEqual([{ state: "st", code: "cd" }, true]);
});

test("started on the phone, the page only offers the app and calls nothing", async () => {
  const w = world();
  await visit(google, "/connect/google#state=st&code=cd&to=app");
  expect(await screen.findByRole("link", { name: "Finish in the YETI app" })).toHaveAttribute("href", "yeti://connect-google?state=st&code=cd");
  expect(at(w, "/finish")).toHaveLength(0);
});

test("with nobody signed in, the page asks them to sign in and finishes nothing", async () => {
  const w = world();
  await visit(google, "/connect/google#state=st&code=cd&to=web");
  await screen.findByRole("button", { name: "Sign in" });
  expect(at(w, "/finish")).toHaveLength(0);
});

test.each(Object.keys(BAD))("finishing Google with a %s token ends signed out and asks to sign in", async (kind) => {
  world({ access: BAD[kind as keyof typeof BAD], routes: { [FINISH]: () => reply(null) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(google, "/connect/google#state=st&code=cd&to=web");
  await screen.findByRole("button", { name: "Sign in" });
  expect(stored()).toBeNull();
});

test.each(["signed out", "refused"])("after %s, a new tab still asks for the password", async (how) => {
  const w = world();
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  if (how === "refused") w.refuse = true;
  await visit(shell);
  if (how === "signed out") await userEvent.click(await screen.findByRole("button", { name: "Sign out" }));
  await screen.findByRole("button", { name: "Sign in" });
  window.sessionStorage.clear(); // the next person opens their own tab
  await visit(shell);
  await userEvent.click(await screen.findByRole("button", { name: "Sign in" }));
  await waitFor(() => expect(leaving).toHaveLength(1));
  expect(new URL(leaving[0]).searchParams.get("prompt")).toBe("login");
  w.refuse = false;
  await throughIssuer(w);
  await waitFor(() => expect(nav.replaced).toEqual(["/"]));
  expect(window.localStorage.length).toBe(0); // signing in clears the mark
});

test("only a path on this site is followed after sign-in", async () => {
  const { localPath } = await import("@/auth");
  for (const to of ["//evil.example", "/\\evil.example", "/\t/evil.example", "https://evil.example", undefined]) expect(localPath(to)).toBe("/");
  expect(localPath("/export")).toBe("/export");
});

const refusedRefresh = () => {
  const w = world();
  w.refuse = true;
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "used", sub: "arnav" }));
  return w;
};

test("a refused refresh on the export page says signed out and offers to sign in", async () => {
  refusedRefresh();
  await visit(exportPage, "/export");
  await userEvent.click(await screen.findByRole("button", { name: "Download my data" }));
  await screen.findByRole("button", { name: "Sign in" });
  expect(screen.getByRole("status")).toHaveTextContent("Signed out");
});

test("a refused refresh on join says signed out, and Join then signs in with the same invite", async () => {
  refusedRefresh();
  await visit(join, "/join#t");
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Signed out");
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  await waitFor(() => expect(leaving).toHaveLength(1));
});

test("a refused refresh while finishing Google asks to sign in and keeps the answer", async () => {
  refusedRefresh();
  await visit(google, "/connect/google#state=st&code=cd&to=web");
  await screen.findByRole("button", { name: "Sign in" });
  expect(window.sessionStorage.getItem("yeti.google")).toContain("cd");
});

test("adding a passkey with a sign-in over ten minutes old signs in again first, then comes back to it", async () => {
  const w = world({ routes: { "GET /v1/passkeys": () => reply({ count: 0, items: [] }) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav", authTime: now() - 3600 }));
  vi.stubGlobal("PublicKeyCredential", class {});
  Object.defineProperty(navigator, "credentials", { value: {}, configurable: true });
  await visit(shell);
  // no way to approve yet, so the app offers one
  await userEvent.click(await screen.findByRole("button", { name: "Add its passkey" }));
  await userEvent.click(await screen.findByRole("button", { name: /Register this browser/ }));
  await waitFor(() => expect(leaving).toHaveLength(1));
  expect(new URL(leaving[0]).searchParams.get("prompt")).toBe("login");
  expect(at(w, "/v1/passkeys/options")).toHaveLength(0);
  await throughIssuer(w);
  await waitFor(() => expect(nav.replaced).toEqual(["/"]));
  await visit(shell);
  expect(await screen.findByRole("heading", { name: "Approvals" })).toBeInTheDocument();
  expect(screen.getByText(/signed in again/)).toBeInTheDocument();
});

test("removing your own last way to approve from People warns first too", async () => {
  const phone = { id: "d1", person: "Arnav", platform: "ios", status: "active", yours: true, user_id: "1", last_seen: null, created_at: "2026-12-01T10:00:00Z" };
  const w = world({
    routes: {
      "GET /v1/devices": () => reply([phone]),
      "GET /v1/passkeys": () => reply({ count: 0, items: [] }),
      "GET /v1/people": () => reply([]),
      "DELETE /v1/devices/d1": () => new Response(null, { status: 204 }),
    },
  });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(shell);
  await userEvent.click(await screen.findByRole("button", { name: /^People/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Remove phone for Arnav" }));
  expect(await screen.findByText(/your last way to approve/)).toBeInTheDocument();
  expect(w.calls.filter((c) => c.method === "DELETE")).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "Remove phone for Arnav" }));
  await waitFor(() => expect(w.calls.filter((c) => c.method === "DELETE")).toHaveLength(1));
});

test("cancelled at Google after starting on the phone, the page offers the way back and calls nothing", async () => {
  const w = world();
  await visit(google, "/connect/google#cancelled=1&to=app");
  expect(await screen.findByRole("link", { name: "Back to the YETI app" })).toHaveAttribute("href", "yeti://connect-google?cancelled=1");
  expect(screen.getByText("Nothing was connected.")).toBeInTheDocument();
  expect(w.calls.filter((c) => c.path.includes("/connect/google"))).toEqual([]);
});

test("cancelled at Google in a browser, the page ends there and calls nothing", async () => {
  const w = world();
  await visit(google, "/connect/google#cancelled=1&to=web");
  expect(await screen.findByRole("link", { name: "Open the YETI app" })).toHaveAttribute("href", "yeti://");
  expect(screen.getByText("Nothing was connected.")).toBeInTheDocument();
  doneOnThisPage();
  expect(w.calls.filter((c) => c.path.includes("/connect/google"))).toEqual([]);
});

test("joining ends on the join page, done, with the way to the app", async () => {
  world({ routes: { "POST /v1/join": () => reply({ display_name: "Priya", role: "partner" }) } });
  window.sessionStorage.setItem("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  await visit(join, "/join#t");
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  expect(await screen.findByRole("status")).toHaveTextContent("open the YETI app");
  expect(screen.getByRole("link", { name: "Open the YETI app" })).toHaveAttribute("href", "yeti://");
  doneOnThisPage();
});

test("a sign-in that fails offers no page the tunnel doesn't serve", async () => {
  world();
  await visit(authPage, "/auth?code=theirs&state=theirs");
  await screen.findByRole("alert");
  doneOnThisPage();
});

test("off Tailscale the owner's screens say so, reach screens say what they show, until it is back", async () => {
  let via = false;
  const w = world({ routes: { "GET /v1/me": () => reply({ id: "1", display_name: "Arnav", role: "owner", personality: "composed", address: null, discord_linked: false, via_tailscale: via }) } });
  await signIn(w);
  await waitFor(() => expect(nav.replaced).toEqual(["/"]));
  await visit(shell);
  await userEvent.click(await screen.findByRole("button", { name: "Usage" }));
  expect(await screen.findByText("Turn on Tailscale to open this")).toBeInTheDocument();
  expect(at(w, "/v1/usage")).toHaveLength(0);
  await userEvent.click(screen.getByRole("button", { name: "History" }));
  expect(await screen.findByText("Only yours. Turn on Tailscale to see everyone's.")).toBeInTheDocument();
  const before = at(w, "/v1/history").length;
  via = true;
  window.dispatchEvent(new Event("focus"));
  await waitFor(() => expect(at(w, "/v1/history").length).toBeGreaterThan(before));
  await waitFor(() => expect(screen.queryByText(/Only yours/)).not.toBeInTheDocument());
});

// Sign-in with the house account, through the real libraries: the issuer is faked at the HTTP level,
// and core judges each token by its audience, its expiry and its signature.
import { AppState } from "react-native";
import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import DeviceKey from "../modules/device-key";
import { forgetOldInstall } from "../src/freshInstall";
import * as WebBrowser from "expo-web-browser";

import { fakeCore, json, type Route } from "./fakeCore";

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));
jest.mock("expo-web-browser", () => ({
  openAuthSessionAsync: jest.fn(),
  dismissBrowser: jest.fn(),
  maybeCompleteAuthSession: jest.fn(),
}));
jest.mock("expo-crypto", () => {
  const node = jest.requireActual("crypto");
  return {
    randomUUID: () => node.randomUUID(),
    getRandomValues: (a: Uint8Array) => node.webcrypto.getRandomValues(a),
    getRandomBytes: (n: number) => new Uint8Array(node.randomBytes(n)),
    digestStringAsync: async (_: string, data: string) => node.createHash("sha256").update(data).digest("base64"),
    CryptoDigestAlgorithm: { SHA256: "SHA-256" },
    CryptoEncoding: { BASE64: "base64" },
  };
});

const mockMarks = new Set<string>();
jest.mock("expo-file-system", () => ({
  Paths: { document: "doc", cache: "cache" },
  File: class {
    constructor(...parts: string[]) {
      this.name = parts.join("/");
    }
    name: string;
    get exists() {
      return mockMarks.has(this.name);
    }
    create() {
      mockMarks.add(this.name);
    }
    delete() {}
  },
  Directory: class {
    exists = false;
    delete() {}
  },
}));
const ISSUER = "https://auth.test/application/o/yeti/";
const AT = "/application/o/yeti";
const store = (SecureStore as unknown as { __store: Map<string, string> }).__store;
const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
const now = () => Math.floor(Date.now() / 1000);

type Token = { aud: string; exp: number; sig: string; sub: string; n: number };
const BAD: Record<string, Partial<Token>> = {
  "wrong audience": { aud: "another-app" },
  expired: { exp: 100 },
  tampered: { sig: "not-ours" },
};

function world(over: { access?: Partial<Token>; idNonce?: string; routes?: Record<string, Route>; devLogin?: boolean } = {}) {
  let n = 0;
  let sub = "arnav";
  let access = over.access ?? {};
  let refreshRefused = false;
  const spent = new Set<string>(); // access tokens core no longer takes
  const asked: URL[] = [];
  let nonce = "";
  jest.mocked(WebBrowser.openAuthSessionAsync).mockImplementation(async (url) => {
    const to = new URL(url);
    asked.push(to);
    nonce = to.searchParams.get("nonce") ?? "";
    return { type: "success", url: `yeti://auth?code=c&state=${to.searchParams.get("state")}` };
  });
  const answer = () => {
    n += 1;
    return json({
      access_token: `a.${b64({ aud: "yeti", exp: now() + 600, sig: "ours", sub, n, ...access })}.s`,
      refresh_token: `r${n}`,
      id_token: `i.${b64({ iss: ISSUER, aud: "yeti", sub, exp: now() + 600, nonce: over.idNonce ?? nonce })}.s`,
      expires_in: 600,
      token_type: "Bearer",
    } as never);
  };
  /** Core's own check of the token, in front of a route. */
  const signed =
    (route: Route): Route =>
    (url, body, headers) => {
      const bearer = headers.get("authorization")?.slice(7) ?? "";
      const claims = bearer ? (JSON.parse(Buffer.from(bearer.split(".")[1], "base64url").toString()) as Token) : null;
      if (!claims || claims.aud !== "yeti" || claims.exp < now() || claims.sig !== "ours" || spent.has(bearer)) return json({ detail: "Sign in first" } as never, 401);
      return route(url, body, headers);
    };
  const core: Record<string, Route> = {
    "GET /v1/auth/config": () => json({ dev_login: !!over.devLogin, issuer: ISSUER, client_id: "yeti" }),
    [`GET ${AT}/.well-known/openid-configuration`]: () =>
      json({ issuer: ISSUER, authorization_endpoint: `${ISSUER}authorize`, token_endpoint: `${ISSUER}token`, revocation_endpoint: `${ISSUER}revoke` } as never),
    [`POST ${AT}/token`]: (_, body) => (refreshRefused && String(body).includes("refresh_token=") ? json({ error: "invalid_grant" } as never, 400) : answer()),
    [`POST ${AT}/revoke`]: () => json({} as never),
    "GET /v1/me": signed(() => json({ id: "1", display_name: "Arnav B", role: "owner", personality: "composed", address: null, discord_linked: false, via_tailscale: true })),
    "GET /v1/devices": signed(() => json([{ id: "d1", person: "Arnav B", platform: "ios", status: "active", yours: true, user_id: "1", last_seen: null, created_at: "2026-12-01T10:00:00Z" } as never])),
    "GET /v1/passkeys": signed(() => json({ count: 0, items: [] })),
    "GET /v1/approvals": signed(() => json([])),
    "GET /v1/discord/link-requests": signed(() => json([])),
    ...Object.fromEntries(Object.entries(over.routes ?? {}).map(([k, r]) => [k, signed(r)])),
  };
  const fake = fakeCore(core);
  global.fetch = fake.impl;
  return {
    fake,
    asked,
    signed,
    calls: (path: string) => fake.calls.filter((c) => c.path === path),
    grants: (kind: string) => fake.calls.filter((c) => String(c.body).includes(`grant_type=${kind}`)),
    spendTokens: () => fake.calls.forEach((c) => c.auth && spent.add(c.auth.slice(7))),
    refuseRefresh: () => (refreshRefused = true),
    becomes: (who: string) => (sub = who),
    goBad: (kind: Partial<Token>) => (access = kind),
  };
}

const original = global.fetch;
afterEach(() => {
  global.fetch = original;
  (global as { __DEV__?: boolean }).__DEV__ = true;
});
beforeEach(() => {
  store.clear();
  jest.clearAllMocks();
});

async function open(url = "/") {
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
}
const signIn = async () => fireEvent.press(await screen.findByRole("button", { name: "Sign in" }));
const inTheApp = () => screen.findByLabelText("Message");

test("signs in with PKCE, keeps only the refresh token, in the Keychain while unlocked", async () => {
  const w = world();
  await open();
  await signIn();
  await inTheApp();
  const [authorize] = w.asked;
  expect(authorize.searchParams.get("code_challenge_method")).toBe("S256");
  expect(authorize.searchParams.get("code_challenge")).toBeTruthy();
  expect(authorize.searchParams.get("state")).toBeTruthy();
  expect(authorize.searchParams.get("nonce")).toBeTruthy();
  expect(authorize.searchParams.get("scope")).toContain("offline_access");
  expect(authorize.searchParams.get("redirect_uri")).toBe("yeti://auth");
  expect(JSON.parse(store.get("yeti.session")!)).toEqual({ refresh: "r1", sub: "arnav" });
  expect(SecureStore.setItemAsync).toHaveBeenCalledWith("yeti.session", expect.any(String), { keychainAccessible: "unlocked-this-device" });
  expect([...store.values()].join()).not.toContain("a.");
  const me = w.calls("/v1/me").at(-1)!;
  expect([me.auth?.startsWith("Bearer a."), me.dev]).toEqual([true, null]);
});

test.each(Object.keys(BAD))("a %s token leaves the phone signed out, not stuck", async (kind) => {
  const w = world({ access: BAD[kind] });
  await open();
  await signIn();
  await screen.findByRole("button", { name: "Sign in" });
  await waitFor(() => expect(store.get("yeti.session")).toBeUndefined());
  expect(w.grants("refresh_token")).toHaveLength(1); // tried once with a new one, then gave up
  expect(w.calls(`${AT}/revoke`)).not.toHaveLength(0);
});

test("an ID token made for another sign-in is refused and nothing is kept", async () => {
  world({ idNonce: "someone-elses" });
  await open();
  await signIn();
  await screen.findByText("The sign-in server's answer didn't check out.");
  expect(store.get("yeti.session")).toBeUndefined();
});

test("core saying the request did not come over Tailscale shuts Arnav's screens", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world({ routes: { "GET /v1/me": () => json({ id: "1", display_name: "Arnav B", role: "owner", personality: "composed", address: null, discord_linked: false, via_tailscale: false } as never) } });
  await open("/usage");
  await screen.findByText("Turn on Tailscale to open this");
  expect(w.calls("/v1/usage")).toHaveLength(0);
});

test.each([
  ["/history", "/v1/history"],
  ["/settings", "/v1/devices"],
])("%s reads again when Tailscale drops under an open screen, so no old rows stay", async (url, path) => {
  const listeners: ((state: string) => void)[] = [];
  // not restored: the preset's own stub is a jest.fn, and restoring it leaves it returning nothing
  jest.spyOn(AppState, "addEventListener").mockImplementation(((_: string, fn: (state: string) => void) => {
    listeners.push(fn);
    return { remove: () => {} };
  }) as never);
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  let via = true;
  const w = world({ routes: { "GET /v1/me": () => json({ id: "1", display_name: "Arnav B", role: "owner", personality: "composed", address: null, discord_linked: false, via_tailscale: via }), "GET /v1/history": () => json([]) } });
  await open(url);
  await waitFor(() => expect(w.calls(path).length).toBeGreaterThan(0));
  const before = w.calls(path).length;
  via = false;
  await act(async () => listeners.forEach((l) => l("active")));
  await waitFor(() => expect(w.calls(path).length).toBeGreaterThan(before));
});

test("a half-typed \"YETI calls you\" stays when Tailscale drops under Settings", async () => {
  const listeners: ((state: string) => void)[] = [];
  jest.spyOn(AppState, "addEventListener").mockImplementation(((_: string, fn: (state: string) => void) => {
    listeners.push(fn);
    return { remove: () => {} };
  }) as never);
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  let via = true;
  const w = world({ routes: { "GET /v1/me": () => json({ id: "1", display_name: "Arnav B", role: "owner", personality: "composed", address: "sir", discord_linked: false, via_tailscale: via }) } });
  await open("/settings");
  await screen.findByDisplayValue("sir");
  await fireEvent.changeText(screen.getByLabelText("YETI calls you"), "sirrah");
  const before = w.calls("/v1/devices").length;
  via = false;
  await act(async () => listeners.forEach((l) => l("active")));
  await waitFor(() => expect(w.calls("/v1/devices").length).toBeGreaterThan(before));
  await act(async () => {});
  expect(screen.getByLabelText("YETI calls you").props.value).toBe("sirrah");
});

test("closing the sign-in page changes nothing", async () => {
  world();
  await open();
  jest.mocked(WebBrowser.openAuthSessionAsync).mockResolvedValueOnce({ type: "cancel" } as never);
  await signIn();
  await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled());
  expect(store.size).toBe(0);
});

test("an expired access token is refreshed once and the request tried again", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world({ routes: { "POST /v1/notices/test": () => json({} as never) } });
  await open("/settings");
  await screen.findByText("Arnav B");
  await waitFor(() => expect(w.calls("/v1/devices").length).toBeGreaterThan(0));
  expect(w.grants("refresh_token")).toHaveLength(1); // many requests at once, one refresh
  w.spendTokens(); // core now calls the held token expired
  const before = w.calls("/v1/me").length;
  await act(async () => void fireEvent.press(screen.getByRole("button", { name: "Send test notice" })));
  await waitFor(() => expect(w.grants("refresh_token")).toHaveLength(2));
  expect(w.calls("/v1/notices/test")).toHaveLength(2);
  expect(w.calls("/v1/me").length).toBe(before);
  expect(store.get("yeti.session")).toBeDefined();
});

test("a refused refresh shows the sign-in again and clears everything", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  store.set("yeti.device-id", "d1");
  const w = world();
  w.refuseRefresh();
  await open();
  await screen.findByRole("button", { name: "Sign in" });
  expect([...store.keys()]).toEqual(["yeti.signed-out"]);
  expect(w.calls("/v1/me")).toHaveLength(0);
  expect(screen.queryByText(/can't reach/i)).toBeNull(); // refused is not "core is off"
});

test("core off at start-up says so and offers to try again, without signing out", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  global.fetch = jest.fn(async () => {
    throw new TypeError("offline");
  }) as never;
  await open();
  await screen.findByRole("button", { name: "Try again" });
  expect(store.get("yeti.session")).toBeDefined();
  const w = world();
  fireEvent.press(screen.getByRole("button", { name: "Try again" }));
  await inTheApp();
  expect(w.grants("refresh_token")).toHaveLength(1);
});

test("sign out removes the push token while it still can, clears the phone, and signs nothing after", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  store.set("yeti.device-id", "d1");
  const w = world({ routes: { "DELETE /v1/devices/d1/push-token": () => new Response(null, { status: 204 }) } });
  await open("/settings");
  fireEvent.press(await screen.findByRole("button", { name: "Sign out Arnav" }));
  await screen.findByRole("button", { name: "Sign in" });
  expect(w.calls("/v1/devices/d1/push-token")[0].auth).toMatch(/^Bearer /);
  expect(Notifications.unregisterForNotificationsAsync).toHaveBeenCalled();
  expect([...store.keys()]).toEqual(["yeti.signed-out"]);
  await waitFor(() => expect(w.calls(`${AT}/revoke`)).toHaveLength(1));
  const later = w.fake.calls.slice(w.fake.calls.findIndex((c) => c.path === `${AT}/revoke`));
  expect(later.map((c) => c.auth).filter(Boolean)).toEqual([]);
});

test("a release build has no dev picker and ignores a saved dev sign-in, whatever core says", async () => {
  (global as { __DEV__?: boolean }).__DEV__ = false;
  store.set("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  const w = world({ devLogin: true });
  await open();
  await screen.findByRole("button", { name: "Sign in" });
  expect(w.calls("/v1/dev/users")).toHaveLength(0);
  expect(screen.queryByText(/Development sign-in/)).toBeNull();
});

test("a first sign-in with no way to approve offers to register this phone", async () => {
  world({ routes: { "GET /v1/devices": () => json([]) } });
  await open();
  await signIn();
  await screen.findByRole("button", { name: "Register with Face ID" });
});

const OLD = () => json({ detail: "Sign in again, then remove this within 10 minutes of signing in." } as never, 400);

test.each([
  ["the same person", "arnav", 2],
  ["someone else", "marco", 1],
])("removing a device with an old sign-in asks to sign in again: %s", async (_, who, deletes) => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  let asked = 0;
  const w = world({
    routes: {
      "DELETE /v1/devices/d1": () => {
        if (asked++) return new Response(null, { status: 204 });
        const refused = OLD();
        refused.headers.set("X-YETI-Sign-In-Again", "1");
        return refused;
      },
    },
  });
  w.becomes(who);
  await open("/settings");
  // the last way to approve warns first
  fireEvent.press(await screen.findByRole("button", { name: "Remove" }));
  await screen.findByText(/your last way to approve/);
  expect(w.calls("/v1/devices/d1")).toHaveLength(0);
  fireEvent.press(screen.getByRole("button", { name: "Remove anyway" }));
  await waitFor(() => expect(w.asked).toHaveLength(1));
  expect(w.asked[0].searchParams.get("prompt")).toBe("login");
  await waitFor(() => expect(JSON.parse(store.get("yeti.session")!).sub).toBe(who));
  await waitFor(() => expect(w.calls("/v1/devices/d1")).toHaveLength(deletes));
});

test.each([
  ["removed", /You've been signed out/],
  ["unknown", /isn't part of this house/],
])("a %s account is signed out and told why", async (kind, words) => {
  const w = world();
  w.fake.fn.mockImplementation(
    ((inner) => async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input));
      return url.pathname === "/v1/me" ? new Response("{}", { status: 401, headers: { "X-YETI-Account": kind } }) : inner(input, init);
    })(w.fake.fn.getMockImplementation()!),
  );
  await open();
  await signIn();
  await screen.findByText(words);
  expect(store.get("yeti.session")).toBeUndefined();
});

test("the link back from the web finishes Google Calendar with the app's own sign-in", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world({ routes: { "POST /v1/connect/google/finish": () => new Response(null, { status: 204 }) } });
  await open("/connect-google?state=st&code=cd");
  await screen.findByText("Your calendar is connected.");
  const [call] = w.calls("/v1/connect/google/finish");
  expect([call.body, call.auth?.startsWith("Bearer ")]).toEqual([{ state: "st", code: "cd" }, true]);
});

test("registering with a sign-in over ten minutes old signs in again first", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav", authTime: now() - 3600 }));
  const w = world({ routes: { "POST /v1/devices/approval-key": () => json({ id: "d9", status: "active" } as never) } });
  await open("/register");
  fireEvent.press(await screen.findByRole("button", { name: "Register with Face ID" }));
  await waitFor(() => expect(store.get("yeti.device-id")).toBe("d9"));
  expect(w.asked.map((u) => u.searchParams.get("prompt"))).toEqual(["login"]);
});

test("after signing out, the next sign-in asks for the password", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world();
  await open("/settings");
  fireEvent.press(await screen.findByRole("button", { name: "Sign out Arnav" }));
  await signIn();
  await inTheApp();
  expect(w.asked[0].searchParams.get("prompt")).toBe("login");
  expect(store.get("yeti.signed-out")).toBeUndefined();
});

test("when someone else signs in, nothing on screen from before is kept", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world({
    routes: {
      "DELETE /v1/devices/d1": () => json({ detail: "Sign in again" } as never, 400),
    },
  });
  const refuse = w.fake.fn.getMockImplementation()!;
  w.fake.fn.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
    const got = await refuse(input, init);
    if (got.status === 400) got.headers.set("X-YETI-Sign-In-Again", "1");
    return got;
  });
  w.becomes("marco");
  await open("/settings");
  fireEvent.press(await screen.findByRole("button", { name: "Remove" }));
  fireEvent.press(await screen.findByRole("button", { name: "Remove anyway" }));
  await waitFor(() => expect(JSON.parse(store.get("yeti.session")!).sub).toBe("marco"));
  // the whole signed-in tree is built again, so the old screen's state is gone with it
  await waitFor(() => expect(screen.queryByText(/your last way to approve/)).toBeNull());
  await inTheApp();
});

test("the Google link says so when core can't be reached, rather than connecting for ever", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  global.fetch = jest.fn(async () => {
    throw new TypeError("offline");
  }) as never;
  await open("/connect-google?state=st&code=cd");
  await screen.findByText(/can't reach/i);
});

test("a development build shows no picker when core says dev login is off", async () => {
  const w = world({ devLogin: false });
  await open();
  await screen.findByRole("button", { name: "Sign in" });
  expect(w.calls("/v1/dev/users")).toHaveLength(0);
  expect(screen.queryByText(/Development sign-in/)).toBeNull();
});

test.each(Object.keys(BAD))("finishing Google with a %s token ends signed out", async (kind) => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world({ access: BAD[kind], routes: { "POST /v1/connect/google/finish": () => new Response(null, { status: 204 }) } });
  await open("/connect-google?state=st&code=cd");
  await waitFor(() => expect(store.get("yeti.session")).toBeUndefined());
  expect(screen.queryByText("Your calendar is connected.")).toBeNull();
  await screen.findByRole("button", { name: /Sign in|Done/ });
  expect(w.grants("refresh_token")).not.toHaveLength(0);
});

test("removing your own last phone from your People page warns first too", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const me = { id: "1", display_name: "Arnav B", role: "owner", grants: [], email: null, discord_linked: false, areas: [], version: "v" };
  const w = world({
    routes: {
      "GET /v1/people": () => json([me] as never),
      "GET /v1/people/1": () => json(me as never),
      "DELETE /v1/devices/d1": () => new Response(null, { status: 204 }),
    },
  });
  await open("/person-detail?id=1");
  fireEvent.press(await screen.findByRole("button", { name: "Remove iPhone" }));
  await screen.findByText(/your last way to approve/);
  expect(w.calls("/v1/devices/d1")).toHaveLength(0);
  fireEvent.press(screen.getByRole("button", { name: "Remove anyway" }));
  await waitFor(() => expect(w.calls("/v1/devices/d1")).toHaveLength(1));
});

test("an action asked for before the sign-in ended is not replayed as whoever signs in next", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world({
    routes: {
      "DELETE /v1/devices/d1": () => {
        const refused = OLD();
        refused.headers.set("X-YETI-Sign-In-Again", "1");
        return refused;
      },
    },
  });
  await open("/settings");
  fireEvent.press(await screen.findByRole("button", { name: "Remove" }));
  await screen.findByText(/your last way to approve/);
  const sheet = jest.mocked(WebBrowser.openAuthSessionAsync).getMockImplementation()!;
  jest.mocked(WebBrowser.openAuthSessionAsync).mockImplementationOnce(async (...args) => {
    // the first person's session ends while the sheet is open, and someone else types their login
    await act(async () => void fireEvent.press(screen.getByRole("button", { name: "Sign out Arnav" })));
    await waitFor(() => expect(store.get("yeti.session")).toBeUndefined());
    w.becomes("marco");
    return sheet(...args);
  });
  fireEvent.press(screen.getByRole("button", { name: "Remove anyway" }));
  // the answer is thrown away: nothing is kept, nothing replayed, and the sign-in screen stays
  await waitFor(() => expect(w.calls(`${AT}/revoke`)).toHaveLength(2));
  await screen.findByRole("button", { name: "Sign in" });
  expect(store.get("yeti.session")).toBeUndefined();
  expect(w.calls("/v1/devices/d1")).toHaveLength(1);
});

const forReal = () =>
  jest.mocked(forgetOldInstall).mockImplementation(jest.requireActual<typeof import("../src/freshInstall")>("../src/freshInstall").forgetOldInstall);

test("after a reinstall nothing left in the Keychain is read: the key and tokens are cleared first", async () => {
  forReal();
  mockMarks.clear();
  for (const [key, value] of [["yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" })], ["yeti.device-id", "d1"], ["yeti.push-token", "p"], ["yeti.dev-user", "{}"], ["yeti.tap-to-talk", "1"]]) store.set(key, value);
  const w = world();
  await open();
  await screen.findByRole("button", { name: "Sign in" });
  expect([...store.keys()]).toEqual([]);
  expect(DeviceKey.deleteKey).toHaveBeenCalled();
  expect(w.grants("refresh_token")).toHaveLength(0);
  expect([...mockMarks]).toEqual(["doc/installed"]);
});

test("an app that was already installed keeps its sign-in", async () => {
  forReal();
  mockMarks.add("doc/installed");
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world();
  await open();
  await inTheApp();
  expect(w.grants("refresh_token")).toHaveLength(1);
});

test("a Keychain that can't be cleared leaves no mark and reads nothing", async () => {
  forReal();
  mockMarks.clear();
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  jest.mocked(SecureStore.deleteItemAsync).mockRejectedValueOnce(new Error("locked"));
  const w = world();
  await open();
  const again = await screen.findByRole("button", { name: "Try again" });
  expect(mockMarks.size).toBe(0);
  expect(w.fake.calls).toEqual([]);
  fireEvent.press(again);
  await screen.findByRole("button", { name: "Sign in" });
  expect(store.size).toBe(0);
});

test("an approval key that can't be wiped is never used: nothing mounts until it is gone", async () => {
  forReal();
  mockMarks.clear();
  store.set("yeti.device-id", "d1");
  jest.mocked(DeviceKey.deleteKey).mockRejectedValueOnce(new Error("KeyFailed"));
  const w = world();
  await open();
  const again = await screen.findByRole("button", { name: "Try again" });
  expect(mockMarks.size).toBe(0);
  expect(w.fake.calls).toEqual([]);
  expect(DeviceKey.sign).not.toHaveBeenCalled();
  fireEvent.press(again);
  await screen.findByRole("button", { name: "Sign in" });
  expect([...mockMarks]).toEqual(["doc/installed"]);
});

test("back from a cancelled Google sign-in, the app says so and sends nothing", async () => {
  store.set("yeti.session", JSON.stringify({ refresh: "r0", sub: "arnav" }));
  const w = world();
  await open("/connect-google?cancelled=1");
  await screen.findByText("Nothing was connected.");
  expect(w.calls("/v1/connect/google/finish")).toHaveLength(0);
});

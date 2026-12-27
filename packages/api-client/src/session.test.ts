import { afterEach, describe, expect, it, vi } from "vitest";

import { checkIdToken, discover, RefusedRefresh, refreshTokens, revokeToken } from "./oidc";
import { createSession, type Saved, type TokenAnswer } from "./session";

const CORE = "http://core.test";

/** A core that judges the token: good ones are those named in `good`. */
function world(over: { refresh?: (t: string) => Promise<TokenAnswer> } = {}) {
  let saved: Saved | null = null;
  let n = 1;
  const good = new Set(["a1"]);
  const used: string[] = [];
  const revoked: string[] = [];
  const seen: { url: string; auth: string | null; dev: string | null; body: string }[] = [];
  const answer = (): TokenAnswer => {
    n += 1;
    good.add(`a${n}`);
    return { access_token: `a${n}`, refresh_token: `r${n}`, expires_in: 600 };
  };
  const refresh = vi.fn(
    over.refresh ??
      (async (t: string) => {
        if (used.includes(t)) throw new RefusedRefresh(); // each one once
        used.push(t);
        return answer();
      }),
  );
  let account: string | null = null;
  const net = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = new Request(input, init);
    const auth = request.headers.get("authorization");
    seen.push({ url: request.url, auth, dev: request.headers.get("x-dev-user"), body: await request.text() });
    if (account) return new Response("{}", { status: 401, headers: { "X-YETI-Account": account } });
    return good.has((auth ?? "").slice(7)) ? Response.json({ ok: true }) : new Response("{}", { status: 401 });
  });
  const onEnd = vi.fn();
  const onAccount = vi.fn();
  let clock = 1_000_000;
  const session = createSession({
    store: { load: async () => saved, save: async (s) => void (saved = s), clear: async () => void (saved = null) },
    refresh,
    revoke: async (t) => void revoked.push(t),
    onEnd,
    onAccount,
    now: () => clock,
  });
  return {
    session, refresh, net, seen, good, revoked, onEnd, onAccount,
    saved: () => saved,
    fetch: session.fetch(CORE, net as typeof fetch),
    signIn: (sub = "me") => session.start({ access_token: "a1", refresh_token: "r1", expires_in: 600 }, sub),
    later: (seconds: number) => (clock += seconds * 1000),
    refuseAs: (kind: string) => (account = kind),
  };
}

afterEach(() => vi.useRealTimers());

describe("the token session", () => {
  it("signs core's requests, strips the dev header, and leaves other origins alone", async () => {
    const w = world();
    await w.signIn();
    await w.fetch(`${CORE}/v1/me`, { headers: { "X-Dev-User": "owner" } });
    await w.fetch("http://elsewhere.test/x");
    await w.fetch(`${CORE}.evil.test/x`);
    expect(w.seen.map((s) => [s.auth, s.dev])).toEqual([["Bearer a1", null], [null, null], [null, null]]);
  });

  it("does nothing at all before anyone signed in with a token (the dev login)", async () => {
    const w = world();
    await w.fetch(`${CORE}/v1/me`, { headers: { "X-Dev-User": "owner" } });
    expect(w.seen[0]).toMatchObject({ auth: null, dev: "owner" });
    expect(w.onEnd).not.toHaveBeenCalled();
  });

  it("keeps only the refresh token and who it is", async () => {
    const w = world();
    await w.signIn();
    expect(w.saved()).toEqual({ refresh: "r1", sub: "me" });
  });

  it("refreshes an access token about to expire, once, before asking", async () => {
    const w = world();
    await w.signIn();
    w.later(550);
    await w.fetch(`${CORE}/v1/me`);
    expect(w.refresh).toHaveBeenCalledTimes(1);
    expect(w.seen.map((s) => s.auth)).toEqual(["Bearer a2"]);
    expect(w.saved()).toEqual({ refresh: "r2", sub: "me" });
  });

  it("refreshes a refused access token once and retries, body and all", async () => {
    const w = world();
    await w.signIn();
    w.good.delete("a1"); // expired at core
    const got = await w.fetch(new Request(`${CORE}/v1/chat`, { method: "POST", body: "hello" }));
    expect(got.status).toBe(200);
    expect(w.seen.map((s) => [s.auth, s.body])).toEqual([["Bearer a1", "hello"], ["Bearer a2", "hello"]]);
    expect(w.refresh).toHaveBeenCalledTimes(1);
    expect(w.onEnd).not.toHaveBeenCalled();
  });

  it("makes one refresh for two requests at once", async () => {
    const w = world();
    await w.signIn();
    w.good.delete("a1");
    const got = await Promise.all([w.fetch(`${CORE}/v1/me`), w.fetch(`${CORE}/v1/approvals`)]);
    expect(got.map((r) => r.status)).toEqual([200, 200]);
    expect(w.refresh).toHaveBeenCalledTimes(1);
  });

  it("signs out when the new token is refused too", async () => {
    const w = world();
    await w.signIn();
    w.good.clear();
    w.net.mockImplementation(async () => new Response("{}", { status: 401 }));
    expect((await w.fetch(`${CORE}/v1/me`)).status).toBe(401);
    expect(w.refresh).toHaveBeenCalledTimes(1);
    expect(w.onEnd).toHaveBeenCalledTimes(1);
    expect(w.saved()).toBeNull();
    expect(w.revoked).toEqual(["r2"]);
  });

  it("signs out on a refused refresh and clears everything", async () => {
    const w = world({ refresh: async () => Promise.reject(new RefusedRefresh()) });
    await w.signIn();
    w.later(700);
    await expect(w.fetch(`${CORE}/v1/me`)).rejects.toThrow();
    expect(w.onEnd).toHaveBeenCalledTimes(1);
    expect(w.saved()).toBeNull();
    expect(w.session.signedIn()).toBe(false);
  });

  it("keeps the session when the issuer can't be reached", async () => {
    const w = world({ refresh: async () => Promise.reject(new TypeError("offline")) });
    await w.signIn();
    w.later(700);
    await expect(w.fetch(`${CORE}/v1/me`)).rejects.toThrow("offline");
    expect(w.onEnd).not.toHaveBeenCalled();
    expect(w.saved()).toEqual({ refresh: "r1", sub: "me" });
  });

  it.each(["removed", "unknown"])("keeps a good token whose person is %s, and says so", async (kind) => {
    const w = world();
    await w.signIn();
    w.refuseAs(kind);
    expect((await w.fetch(`${CORE}/v1/me`)).status).toBe(401);
    expect(w.onAccount).toHaveBeenCalledWith(kind);
    expect(w.refresh).not.toHaveBeenCalled();
    expect(w.session.signedIn()).toBe(true);
  });

  it("signs nothing after sign out, and revokes", async () => {
    const w = world();
    await w.signIn();
    await w.session.end();
    await w.fetch(`${CORE}/v1/me`, { headers: { "X-Dev-User": "owner" } });
    expect(w.seen.at(-1)).toMatchObject({ auth: null, dev: null });
    expect(w.saved()).toBeNull();
    expect(w.revoked).toEqual(["r1"]);
  });

  it("is not revived by a refresh that lands after sign out", async () => {
    let land!: (a: TokenAnswer) => void;
    const w = world({ refresh: () => new Promise((r) => (land = r)) });
    await w.signIn();
    w.later(700);
    const asked = w.fetch(`${CORE}/v1/me`).catch(() => "refused");
    await vi.waitFor(() => expect(w.refresh).toHaveBeenCalled());
    await w.session.end();
    land({ access_token: "a9", refresh_token: "r9", expires_in: 600 });
    await asked;
    expect(w.session.signedIn()).toBe(false);
    expect(w.saved()).toBeNull();
    expect(w.revoked).toContain("r9");
    expect(w.seen.filter((s) => s.auth)).toEqual([]);
  });

  it("comes back after a reload with the saved refresh token", async () => {
    const w = world();
    await w.signIn();
    const again = createSession({
      store: { load: async () => w.saved(), save: async () => {}, clear: async () => {} },
      refresh: w.refresh, revoke: async () => {}, onEnd: vi.fn(), onAccount: vi.fn(),
    });
    expect(await again.resume()).toBe(true);
    await again.fetch(CORE, w.net as typeof fetch)(`${CORE}/v1/me`);
    expect(w.seen.at(-1)?.auth).toBe("Bearer a2");
  });

  it("refreshes by itself shortly before expiry, unless the app is in the background", async () => {
    vi.useFakeTimers();
    for (const [awake, times] of [[true, 1], [false, 0]] as const) {
      const refresh = vi.fn(async () => ({ access_token: "a2", refresh_token: "r2", expires_in: 600 }));
      const session = createSession({
        store: { load: async () => null, save: async () => {}, clear: async () => {} },
        refresh, revoke: async () => {}, onEnd: vi.fn(), onAccount: vi.fn(), awake: () => awake,
      });
      await session.start({ access_token: "a1", refresh_token: "r1", expires_in: 600 }, "me");
      await vi.advanceTimersByTimeAsync(545_000);
      expect(refresh).toHaveBeenCalledTimes(times);
      await session.end();
    }
  });

  it("keeps a new refresh token it could not write, and writes it later", async () => {
    let fail = true;
    let saved: Saved | null = null;
    const session = createSession({
      store: {
        load: async () => saved,
        save: async (s) => {
          if (fail && s.refresh === "r2") throw new Error("locked");
          saved = s;
        },
        clear: async () => {},
      },
      refresh: async () => ({ access_token: "a2", refresh_token: "r2", expires_in: 600 }),
      revoke: async () => {}, onEnd: vi.fn(), onAccount: vi.fn(),
    });
    await session.start({ access_token: "a1", refresh_token: "r1", expires_in: 30 }, "me");
    expect(await session.token()).toBe("a2");
    fail = false;
    await session.token();
    expect(saved).toEqual({ refresh: "r2", sub: "me" });
  });

  it("knows a sign-in too old to add a device, and keeps that through a refresh", async () => {
    const w = world();
    await w.session.start({ access_token: "a1", refresh_token: "r1", expires_in: 600 }, "me", 1000);
    expect(w.session.stale()).toBe(false);
    w.later(600);
    await w.session.token();
    expect([w.session.stale(), w.saved()?.authTime]).toEqual([true, 1000]);
  });

  it("after a page reload, still knows who was signed in and revokes their token", async () => {
    let saved: Saved | null = { sub: "me", refresh: "r-old" };
    const revoke = vi.fn(async () => {});
    const session = createSession({
      store: { load: async () => saved, save: async (s) => void (saved = s), clear: async () => void (saved = null) },
      refresh: async () => ({ access_token: "a", refresh_token: "r9" }),
      revoke,
      onEnd: () => {},
      onAccount: () => {},
    });
    expect(await session.start({ access_token: "a1", refresh_token: "r1" }, "someone-else")).toBe(true);
    expect(revoke).toHaveBeenCalledWith("r-old");
  });

  it("never retries or signs out on an answer meant for the person before", async () => {
    for (const headers of [undefined, { "X-YETI-Account": "removed" }]) {
      let answer: (r: Response) => void = () => {};
      const sent: string[] = [];
      const onAccount = vi.fn();
      const onEnd = vi.fn();
      const session = createSession({
        store: { load: async () => null, save: async () => {}, clear: async () => {} },
        refresh: async () => ({ access_token: "b2", refresh_token: "rb2" }),
        revoke: async () => {},
        onEnd,
        onAccount,
      });
      await session.start({ access_token: "a", refresh_token: "ra" }, "anna");
      const call = session.fetch("http://core", (async (_: unknown, init?: RequestInit) => {
        sent.push(new Headers(init?.headers).get("Authorization")!);
        return new Promise<Response>((done) => (answer = done));
      }) as typeof fetch)("http://core/v1/notes", { method: "POST" });
      await vi.waitFor(() => expect(sent).toHaveLength(1));
      await session.start({ access_token: "b", refresh_token: "rb" }, "ben");
      answer(new Response(null, { status: 401, headers }));
      expect((await call).status).toBe(401);
      expect([sent, onAccount.mock.calls, onEnd.mock.calls]).toEqual([["Bearer a"], [], []]);
      expect(session.sub()).toBe("ben");
    }
  });

  it("revokes with a request that outlives the page", async () => {
    const net = vi.fn(async () => new Response("{}"));
    await revokeToken({ revocation_endpoint: "https://auth.test/revoke" }, "yeti", "r", net);
    expect(net.mock.calls[0]).toEqual(["https://auth.test/revoke", expect.objectContaining({ keepalive: true })]);
  });

  it("says when signing in again brought someone else, and revokes what was held", async () => {
    const w = world();
    expect(await w.signIn("me")).toBe(false);
    expect(await w.session.start({ access_token: "a1", refresh_token: "r7", expires_in: 600 }, "them")).toBe(true);
    expect(w.revoked).toEqual(["r1"]);
  });
});

const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
const idToken = (over: object = {}) =>
  `x.${b64({ iss: "https://auth.test/o/", aud: "app", sub: "s", exp: 2000, nonce: "n", ...over })}.y`;
const expected = { issuer: "https://auth.test/o/", clientId: "app", nonce: "n", now: 1000_000 };

describe("the issuer's answers", () => {
  it("accepts an ID token made for this sign-in", () => {
    expect(checkIdToken(idToken(), expected).sub).toBe("s");
  });

  it.each([{ nonce: "other" }, { nonce: undefined }, { iss: "https://evil.test/" }, { aud: "other" }, { exp: 100 }, { sub: undefined }])(
    "refuses an ID token with %o",
    (over) => expect(() => checkIdToken(idToken(over), expected)).toThrow(),
  );

  it("refuses when there is none", () => expect(() => checkIdToken(undefined, expected)).toThrow());

  it("reads discovery from the issuer, and refuses another issuer's", async () => {
    const found = { issuer: "https://auth.test/o/", authorization_endpoint: "a", token_endpoint: "t" };
    const net = vi.fn(async () => Response.json(found));
    expect(await discover(found.issuer, net)).toMatchObject(found);
    expect(net).toHaveBeenCalledWith("https://auth.test/o/.well-known/openid-configuration");
    await expect(discover("https://other.test/o/", net)).rejects.toThrow();
  });

  it("tells a refused refresh from a server that is down", async () => {
    const meta = { token_endpoint: "https://auth.test/token" };
    const say = (status: number, body: object) => vi.fn(async () => Response.json(body, { status }));
    await expect(refreshTokens(meta, "app", "r", say(400, { error: "invalid_grant" }))).rejects.toBeInstanceOf(RefusedRefresh);
    for (const net of [say(503, {}), say(500, { error: "server_error" })]) {
      await expect(refreshTokens(meta, "app", "r", net)).rejects.not.toBeInstanceOf(RefusedRefresh);
    }
  });

  it("revokes when the issuer offers it, and says nothing when it doesn't", async () => {
    const net = vi.fn(async (_url: string, _init?: RequestInit) => new Response("{}"));
    await revokeToken({}, "app", "r", net);
    expect(net).not.toHaveBeenCalled();
    await revokeToken({ revocation_endpoint: "https://auth.test/revoke" }, "app", "r", net);
    expect(String(net.mock.calls[0][1]?.body)).toBe("token=r&token_type_hint=refresh_token&client_id=app");
  });
});

it("a retry that fails after someone else signed in leaves their sign-in alone", async () => {
  const w = world();
  await w.signIn();
  let calls = 0;
  w.net.mockImplementation(async () => {
    if (++calls === 2) await w.session.start({ access_token: "a9", refresh_token: "r9", expires_in: 600 }, "them");
    return new Response("{}", { status: 401 });
  });
  expect((await w.fetch(`${CORE}/v1/me`)).status).toBe(401);
  expect(calls).toBe(2);
  expect(w.onEnd).not.toHaveBeenCalled();
  expect(w.saved()).toEqual({ refresh: "r9", sub: "them" });
});

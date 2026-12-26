// The token session of both apps. The access token lives in memory only; the refresh token goes to
// the platform's store and is used once (rotation), so only one refresh is ever in flight.
import { RefusedRefresh } from "./oidc";

export type TokenAnswer = { access_token: string; refresh_token?: string; expires_in?: number; id_token?: string };
/** `authTime`: when the person signed in at the issuer (seconds). A refresh keeps it. */
export type Saved = { refresh: string; sub: string; authTime?: number };
export type Store = {
  load: () => Promise<Saved | null>;
  save: (saved: Saved) => Promise<void>;
  clear: () => Promise<void>;
};

type Options = {
  store: Store;
  refresh: (refreshToken: string) => Promise<TokenAnswer>;
  revoke: (refreshToken: string) => Promise<void>;
  /** The sign-in is over: refused. (Not called for a sign-out the person asked for.) */
  onEnd: () => void;
  /** A good token whose person may not come in: core's `X-YETI-Account`. */
  onAccount: (kind: "removed" | "unknown") => void;
  /** False while the app is in the background: no refresh by timer then. */
  awake?: () => boolean;
  now?: () => number;
};

const EARLY = 60_000; // refresh this long before the access token expires
const FRESH = 9.5 * 60_000; // core wants a sign-in under 10 minutes old to add or remove a device

export function createSession({ store, refresh, revoke, onEnd, onAccount, awake = () => true, now = Date.now }: Options) {
  let held: Saved | null = null;
  let access: { token: string; expires: number } | null = null;
  let tokens = false; // once signed in with a token, the dev header is never sent again
  let generation = 0; // moves at every sign-out, so a late answer can't bring the session back
  let pending: Promise<string | null> | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let unsaved = false;

  const drop = (refreshToken: string) => void revoke(refreshToken).catch(() => {});

  async function write() {
    if (!held) return;
    try {
      await store.save(held);
      unsaved = false;
    } catch {
      unsaved = true; // the new token is still in memory, and is written again at the next use
    }
  }

  function keep(answer: TokenAnswer) {
    const life = (answer.expires_in ?? 600) * 1000;
    access = { token: answer.access_token, expires: now() + life };
    clearTimeout(timer);
    timer = setTimeout(() => awake() && void renew().catch(() => {}), Math.max(life - EARLY, 1000));
  }

  function forget() {
    generation += 1;
    clearTimeout(timer);
    const was = held;
    held = null;
    access = null;
    pending = null;
    return was;
  }

  async function end() {
    const was = forget();
    if (was) drop(was.refresh);
    await store.clear().catch(() => {});
  }

  function renew(): Promise<string | null> {
    if (pending) return pending;
    if (!held) return Promise.resolve(null);
    const mine = generation;
    const using = held;
    const asked = (async () => {
      try {
        const answer = await refresh(using.refresh);
        if (mine !== generation) {
          if (answer.refresh_token) drop(answer.refresh_token);
          return null;
        }
        held = { ...using, refresh: answer.refresh_token ?? using.refresh };
        await write(); // saved before anything waiting goes on
        if (mine !== generation) return null;
        keep(answer);
        return answer.access_token;
      } catch (error) {
        if (error instanceof RefusedRefresh && mine === generation) {
          await end();
          onEnd();
        }
        throw error;
      }
    })();
    pending = asked;
    const done = () => void (pending === asked && (pending = null));
    asked.then(done, done);
    return asked;
  }

  /** A token with some life left, refreshed first if need be. Null when signed out. */
  async function token(): Promise<string | null> {
    if (unsaved) await write();
    if (access && access.expires - now() > EARLY) return access.token;
    return renew();
  }

  return {
    signedIn: () => held !== null,
    token,
    /** The access token if one is in hand, for an `<Image>`'s headers. */
    current: () => access?.token ?? null,
    end,
    /** After a sign-in. True when it brought a different person than the one signed in. */
    async start(answer: TokenAnswer, sub: string, authTime?: number): Promise<boolean> {
      if (!answer.refresh_token) throw new Error("The sign-in server gave no refresh token.");
      // a web sign-in comes back to a fresh page, so who was here is read from the store
      const was = forget() ?? (await store.load().catch(() => null));
      if (was && was.refresh !== answer.refresh_token) drop(was.refresh);
      tokens = true;
      held = { sub, refresh: answer.refresh_token, ...(authTime && { authTime }) };
      keep(answer);
      await write();
      return !!was && was.sub !== sub;
    },
    /** At start-up. A store that can't be read throws: that is not "signed out". */
    async resume(): Promise<boolean> {
      const saved = await store.load();
      if (!saved) return false;
      tokens = true;
      held = saved;
      return true;
    },
    sub: () => held?.sub ?? null,
    /** Signed in too long ago to add an approval device. Unknown counts as fresh: core decides. */
    stale: () => !!held?.authTime && now() - held.authTime * 1000 > FRESH,
    /** `fetch` that signs requests to core, and only to core. */
    fetch(coreUrl: string, base?: typeof fetch): typeof fetch {
      const net: typeof fetch = (input, init) => (base ?? fetch)(input, init);
      return (async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = typeof input === "string" ? input : "url" in input ? input.url : String(input);
        if (!tokens || !url.startsWith(`${coreUrl}/`)) return net(input, init);

        // a Request's body is read by sending it, so each try gets its own copy
        const spare = typeof input === "object" && "clone" in input ? input : null;
        const send = (bearer: string | null) => {
          const headers = new Headers(init?.headers ?? (spare ? spare.headers : undefined));
          headers.delete("X-Dev-User");
          if (bearer) headers.set("Authorization", `Bearer ${bearer}`);
          // one argument for a Request, as openapi-fetch sends it
          return spare ? net(new Request(spare.clone(), { headers })) : net(input, { ...init, headers });
        };

        const first = await token();
        const asker = held?.sub;
        const response = await send(first);
        // an answer meant for someone who has since been replaced is nobody else's business
        if (response.status !== 401 || held?.sub !== asker) return response;
        const account = response.headers.get("X-YETI-Account");
        if (account === "removed" || account === "unknown") {
          onAccount(account);
          return response;
        }
        if (!first) return response;
        // a newer token may have arrived while this one was in the air
        const second = access && access.token !== first ? access.token : await renew();
        if (!second || held?.sub !== asker) return response;
        const again = await send(second);
        if (again.status === 401 && !again.headers.get("X-YETI-Account") && access?.token === second) {
          await end();
          onEnd();
        }
        return again;
      }) as typeof fetch;
    },
  };
}

export type Session = ReturnType<typeof createSession>;

// Who is using this phone. Signed in with an account, the tokens say so (signIn.ts, and the shared
// token session). In a development build only, the dev picker's role goes in X-Dev-User instead.
import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AppState } from "react-native";
import { createApi, createSession, UNREACHABLE, type Session, RefusedRefresh } from "@yeti/api-client";

import { API_URL } from "./config";
import DeviceKey from "../modules/device-key";
import contract from "../modules/device-key/contract.json";
import { clearPushToken, PUSH_TOKEN } from "./push";
import { askIssuer, server, store } from "./signIn";

/** `away`: the owner, and core says this request did not come over Tailscale. */
export type Me = { role: string; name: string; away?: boolean };

const USER = "yeti.dev-user";
export const DEVICE_ID = "yeti.device-id";
export const KEY_LABEL = contract.key_label;
export const NO_ACCESS = "This account isn't part of this house. If that's a mistake, ask Arnav.";

type Api = ReturnType<typeof createApi>;
type Answer = { response: Response };

type Ctx = {
  /** undefined while the saved sign-in is still being read. */
  me: Me | null | undefined;
  /** The dev picker's sign-in. */
  signIn: (me: Me) => Promise<void>;
  /** With the house account. False when the person closed the sign-in page. */
  signInWithAccount: () => Promise<boolean>;
  /** `reason` "removed" shows the signed-out screen. Everything on the phone is deleted either way. */
  signOut: (reason?: "removed") => Promise<void>;
  removed: boolean;
  /** Why nobody is signed in, or why the saved sign-in couldn't be checked. */
  problem: string | null;
  retry: () => void;
  api: Api;
  /** `fetch` that signs requests to core, for the streams and uploads. */
  authFetch: (base?: typeof fetch) => typeof fetch;
  /** Headers for an `<Image>` of something on core. */
  imageHeaders: () => Promise<Record<string, string>>;
  /** Runs a call core may refuse for an old sign-in: signs in again, then runs it once more. */
  fresh: <T extends Answer>(call: () => Promise<T>) => Promise<T>;
  /** Signs in again if the sign-in is too old to add a device. False: don't go on. */
  freshFirst: () => Promise<boolean>;
};

const SIGNED_OUT = "yeti.signed-out";

const SessionContext = createContext<Ctx | null>(null);

/** Everything about the person who was here, on this phone. */
async function forgetPerson() {
  await DeviceKey.deleteKey(KEY_LABEL).catch(() => {});
  for (const key of [DEVICE_ID, USER, PUSH_TOKEN]) await SecureStore.deleteItemAsync(key).catch(() => {});
  await Notifications.unregisterForNotificationsAsync().catch(() => {});
  await Notifications.setBadgeCountAsync(0).catch(() => {});
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [removed, setRemoved] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const leaving = useRef(false);
  const left = useRef<(why: "refused" | "removed" | "unknown") => void>(() => {});

  const [tokens] = useState<Session>(() =>
    createSession({
      store,
      refresh: server.refresh,
      revoke: server.revoke,
      onEnd: () => left.current("refused"),
      onAccount: (kind) => left.current(kind),
      awake: () => AppState.currentState !== "background",
    }),
  );
  const authFetch = useCallback((base?: typeof fetch) => tokens.fetch(API_URL, base), [tokens]);
  const apiFor = useCallback((role: string | undefined) => createApi(role, { baseUrl: API_URL, fetchImpl: authFetch() }), [authFetch]);

  /** Whose account this is, from core. Refusals are handled by the token session. */
  const whoAmI = useCallback(async () => {
    const { data } = await apiFor(undefined).GET("/v1/me");
    if (data) setMe({ role: data.role, name: data.display_name, away: data.role === "owner" && data.via_tailscale === false });
    return data;
  }, [apiFor]);

  const signOut = useCallback(
    async (reason?: "removed") => {
      if (leaving.current) return; // the calls below can themselves be refused
      leaving.current = true;
      try {
        // core stops pushing here, while the sign-in still works
        if (me && reason !== "removed") {
          const cleared = clearPushToken(apiFor(me.role)).catch(() => {});
          await Promise.race([cleared, new Promise((done) => setTimeout(done, 3000))]); // never held up by a dead network
        }
        await forgetPerson();
        await tokens.end();
        // the next sign-in asks for the password, whatever the issuer remembers
        await SecureStore.setItemAsync(SIGNED_OUT, "1").catch(() => {});
        setRemoved(reason === "removed");
        setMe(null);
      } finally {
        leaving.current = false;
      }
    },
    [me, apiFor, tokens],
  );
  left.current = (why) => {
    if (leaving.current) return;
    if (why === "unknown") setProblem(NO_ACCESS);
    void signOut(why === "removed" ? "removed" : undefined);
  };

  useEffect(() => {
    let live = true;
    setProblem(null);
    setMe(undefined);
    void (async () => {
      try {
        if (await tokens.resume()) {
          // shortcut: no saved copy of who this is, so starting up needs core
          if (!(await whoAmI()) && tokens.signedIn() && live) setProblem(UNREACHABLE);
          return;
        }
        const raw = __DEV__ ? await SecureStore.getItemAsync(USER) : null;
        if (live) setMe(raw ? (JSON.parse(raw) as Me) : null);
      } catch (error) {
        // a locked Keychain or a core that is off is not "signed out": say so and offer to retry
        if (live && !(error instanceof RefusedRefresh)) setProblem(UNREACHABLE);
      }
    })();
    return () => {
      live = false;
    };
  }, [attempt, tokens, whoAmI]);

  // Tailscale is switched on and off outside the app: ask again each time it comes back
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => {
      if (state === "active" && tokens.signedIn()) void whoAmI().catch(() => {});
    });
    return () => sub?.remove();
  }, [tokens, whoAmI]);

  const signIn = useCallback(
    async (next: Me) => {
      if (!__DEV__) return;
      await SecureStore.setItemAsync(USER, JSON.stringify(next));
      // starts the 10-minute window in which a first phone can become active
      await apiFor(next.role).POST("/v1/dev/sign-in").catch(() => {});
      setRemoved(false);
      setMe(next);
    },
    [apiFor],
  );

  const signInWithAccount = useCallback(async () => {
    setProblem(null);
    const got = await askIssuer(!!(await SecureStore.getItemAsync(SIGNED_OUT)));
    if (!got) return false;
    await SecureStore.deleteItemAsync(SIGNED_OUT).catch(() => {});
    await SecureStore.deleteItemAsync(USER).catch(() => {});
    await tokens.start(got.answer, got.sub, got.authTime);
    setRemoved(false);
    await whoAmI();
    return tokens.signedIn();
  }, [tokens, whoAmI]);

  /** Signs in again. False when it didn't happen, or brought someone else. */
  const signInAgain = useCallback(async () => {
    const asker = tokens.sub(); // the session can end while the sheet is open
    const got = await askIssuer(true);
    if (!got) return false;
    if (tokens.sub() !== asker) {
      // that sign-in ended, and whoever typed just now asked for none of this: keep nothing
      if (got.answer.refresh_token) void server.revoke(got.answer.refresh_token).catch(() => {});
      return false;
    }
    if (!(await tokens.start(got.answer, got.sub, got.authTime))) return true;
    // someone else signed in: nothing of the first person's carries over, the action least of all
    await forgetPerson();
    setAttempt((n) => n + 1); // starts again from nothing, so no screen keeps what it had loaded
    return false;
  }, [tokens]);

  const fresh = useCallback(
    async <T extends Answer>(call: () => Promise<T>): Promise<T> => {
      const first = await call();
      if (!first.response.headers?.get("x-yeti-sign-in-again") || !tokens.signedIn()) return first;
      return (await signInAgain()) ? call() : first;
    },
    [tokens, signInAgain],
  );

  /** Before making a new key: an old sign-in is renewed first. */
  const freshFirst = useCallback(async () => !tokens.stale() || signInAgain(), [tokens, signInAgain]);

  const imageHeaders = useCallback(async (): Promise<Record<string, string>> => {
    const token = await tokens.token().catch(() => null);
    return token ? { Authorization: `Bearer ${token}` } : __DEV__ && me ? { "X-Dev-User": me.role } : {};
  }, [tokens, me]);

  const api = useMemo(() => apiFor(me?.role), [apiFor, me?.role]);
  const value = useMemo(
    () => ({ me, signIn, signInWithAccount, signOut, removed, problem, retry: () => setAttempt((n) => n + 1), api, authFetch, imageHeaders, fresh, freshFirst }),
    [me, signIn, signInWithAccount, signOut, removed, problem, api, authFetch, imageHeaders, fresh, freshFirst],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Ctx {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession outside SessionProvider");
  return ctx;
}

// Dev sign-in only: the picked person's role goes in X-Dev-User. Real sign-in (Authentik) replaces this file.
import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { createApi } from "@yeti/api-client";

import { API_URL } from "./config";
import DeviceKey from "../modules/device-key";
import contract from "../modules/device-key/contract.json";
import { clearPushToken } from "./push";

export type Me = { role: string; name: string };

const USER = "yeti.dev-user";
export const DEVICE_ID = "yeti.device-id";
export const KEY_LABEL = contract.key_label;

type Ctx = {
  /** undefined while the saved sign-in is still being read. */
  me: Me | null | undefined;
  signIn: (me: Me) => Promise<void>;
  /** `reason` "removed" shows the signed-out screen. Everything on the phone is deleted either way. */
  signOut: (reason?: "removed") => Promise<void>;
  removed: boolean;
  api: ReturnType<typeof createApi>;
};

const SessionContext = createContext<Ctx | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [removed, setRemoved] = useState(false);

  useEffect(() => {
    SecureStore.getItemAsync(USER).then((raw) => setMe(raw ? (JSON.parse(raw) as Me) : null), () => setMe(null));
  }, []);

  const signIn = useCallback(async (next: Me) => {
    await SecureStore.setItemAsync(USER, JSON.stringify(next));
    // starts the 10-minute window in which a first phone can become active
    await createApi(next.role, { baseUrl: API_URL }).POST("/v1/dev/sign-in").catch(() => {});
    setRemoved(false);
    setMe(next);
  }, []);

  const signOut = useCallback(async (reason?: "removed") => {
    // Nothing stays on the phone: core stops pushing here, then the approval key and the saved sign-in go.
    if (me) await clearPushToken(createApi(me.role, { baseUrl: API_URL })).catch(() => {});
    await DeviceKey.deleteKey(KEY_LABEL).catch(() => {});
    await SecureStore.deleteItemAsync(DEVICE_ID).catch(() => {});
    await SecureStore.deleteItemAsync(USER).catch(() => {});
    setRemoved(reason === "removed");
    setMe(null);
  }, [me]);

  const value = useMemo(
    () => ({ me, signIn, signOut, removed, api: createApi(me?.role, { baseUrl: API_URL }) }),
    [me, signIn, signOut, removed],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export function useSession(): Ctx {
  const ctx = useContext(SessionContext);
  if (!ctx) throw new Error("useSession outside SessionProvider");
  return ctx;
}

// Real sign-in on the phone: authorization code with PKCE in the system's sign-in sheet. The refresh
// token goes to the Keychain, readable only while the phone is unlocked and never into a backup.
import { AuthRequest, CodeChallengeMethod, exchangeCodeAsync, Prompt } from "expo-auth-session";
import * as Crypto from "expo-crypto";
import * as SecureStore from "expo-secure-store";
import { checkIdToken, SCOPES, signInServer, type Store, type TokenAnswer } from "@yeti/api-client";

import { API_URL } from "./config";

export const REDIRECT = "yeti://auth";
export const SESSION = "yeti.session";

export const server = signInServer(API_URL);

export const store: Store = {
  load: async () => {
    const raw = await SecureStore.getItemAsync(SESSION);
    return raw ? JSON.parse(raw) : null;
  },
  save: (saved) => SecureStore.setItemAsync(SESSION, JSON.stringify(saved), { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY }),
  clear: () => SecureStore.deleteItemAsync(SESSION),
};

/** Shows the issuer's sign-in page. Null when the person closed it. `again` makes them sign in even
 *  if the issuer still remembers them, so core sees a fresh sign-in. */
export async function askIssuer(again = false): Promise<{ answer: TokenAnswer; sub: string; authTime?: number } | null> {
  const { meta, clientId } = await server.server();
  const nonce = Crypto.randomUUID();
  const request = new AuthRequest({
    clientId,
    redirectUri: REDIRECT,
    scopes: SCOPES,
    codeChallengeMethod: CodeChallengeMethod.S256,
    extraParams: { nonce },
    ...(again && { prompt: Prompt.Login }),
  });
  const discovery = { authorizationEndpoint: meta.authorization_endpoint, tokenEndpoint: meta.token_endpoint };
  // no shared cookies: signing out of YETI must not leave the next person signed in at the issuer
  const result = await request.promptAsync(discovery, { preferEphemeralSession: true });
  if (result.type === "cancel" || result.type === "dismiss") return null;
  if (result.type !== "success") throw new Error("Sign-in didn't finish. Please try again.");
  const got = await exchangeCodeAsync(
    { clientId, code: result.params.code, redirectUri: REDIRECT, extraParams: { code_verifier: request.codeVerifier! } },
    discovery,
  );
  const { sub, authTime } = checkIdToken(got.idToken, { issuer: meta.issuer, clientId, nonce });
  return { answer: { access_token: got.accessToken, refresh_token: got.refreshToken, expires_in: got.expiresIn }, sub, authTime };
}

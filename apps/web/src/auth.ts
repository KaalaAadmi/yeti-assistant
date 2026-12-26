// Sign-in with the house account: authorization code with PKCE, `state` and `nonce` checked.
// `oidc-client-ts` builds the request and trades the code; refreshing is the shared session's job.
import { checkIdToken, SCOPES } from "@yeti/api-client";
import { OidcClient, WebStorageStateStore } from "oidc-client-ts";

import { server, session, SIGNED_OUT } from "@/api/session";
import { setMe } from "@/session";

export const NO_ACCESS = "This account isn't part of this house. If that's a mistake, ask Arnav.";

/** What the sign-in is for, kept in this tab while the browser is at the issuer. */
export type After = { to?: string; page?: string; note?: string; invite?: string };

async function oidc() {
  const { meta, clientId } = await server.server();
  const client = new OidcClient({
    authority: meta.issuer,
    client_id: clientId,
    redirect_uri: `${window.location.origin}/auth`,
    scope: SCOPES.join(" "),
    metadata: meta,
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }), // never localStorage
  });
  return { meta, clientId, client };
}

/** Leaves for the issuer. `again` makes the person sign in even if it still remembers them. */
export async function startSignIn(after: After = {}, again = false): Promise<void> {
  const { client } = await oidc();
  const nonce = crypto.randomUUID();
  const prompt = again || window.localStorage.getItem(SIGNED_OUT) ? "login" : undefined;
  const request = await client.createSigninRequest({ state: { ...after, nonce }, nonce, prompt });
  window.location.assign(request.url);
}

const finishing = new Map<string, Promise<After>>(); // a code works once, whatever renders twice

export function finishSignIn(url: string): Promise<After> {
  let done = finishing.get(url);
  if (!done) {
    finishing.set(
      url,
      (done = (async () => {
        const { meta, clientId, client } = await oidc();
        const got = await client.processSigninResponse(url);
        const { nonce, ...after } = got.userState as After & { nonce: string };
        const { sub, authTime } = checkIdToken(got.id_token, { issuer: meta.issuer, clientId, nonce });
        const answer = { access_token: got.access_token, refresh_token: got.refresh_token, expires_in: got.expires_in };
        const changed = await session.start(answer, sub, authTime);
        window.localStorage.removeItem(SIGNED_OUT);
        setMe(null); // a dev sign-in left in this tab is over
        // someone else signed in: what the first person was doing doesn't carry over, only the page
        // they were going to (`/` is not served through the tunnel)
        return changed ? { to: after.to } : after;
      })()),
    );
  }
  return done;
}

export async function signOut(): Promise<void> {
  await session.end();
  setMe(null);
  for (const key of Object.keys(window.sessionStorage)) {
    if (key.startsWith("oidc.") || key.startsWith("yeti.")) window.sessionStorage.removeItem(key);
  }
  window.localStorage.setItem(SIGNED_OUT, "1");
}

/** True when there is a sign-in in this tab to use. */
export const signedIn = async () => session.signedIn() || session.resume();

export const NO_ISSUER = "The sign-in server can't be reached. Please try again.";

/** Core refused a call for an old sign-in: go and sign in again. True when leaving. */
export function askedAgain(response: Response, page: string, failed: (words: string) => void): boolean {
  if (!response.headers?.get("x-yeti-sign-in-again") || !session.signedIn()) return false;
  startSignIn({ page, note: "You've signed in again. Now press it once more." }, true).catch(() => failed(NO_ISSUER));
  return true;
}

/** Before making a new passkey: an old sign-in is renewed first. True when leaving. */
export function staleSignIn(page: string, failed: (words: string) => void): boolean {
  if (!session.stale()) return false;
  startSignIn({ page, note: "You've signed in again. Now add the passkey." }, true).catch(() => failed(NO_ISSUER));
  return true;
}

/** Only a path on this site: never somewhere a link could send the person. */
export const localPath = (to: string | undefined) =>
  to?.startsWith("/") && new URL(to, window.location.origin).origin === window.location.origin ? to : "/";

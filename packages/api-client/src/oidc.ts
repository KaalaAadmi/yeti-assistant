// The few calls to the issuer both apps make themselves. The sign-in redirect and the code exchange
// belong to each platform's library; refreshing and revoking are here so one code handles rotation.
import type { TokenAnswer } from "./session";

export type Metadata = {
  issuer: string;
  authorization_endpoint: string;
  token_endpoint: string;
  revocation_endpoint?: string;
};

/** The issuer no longer honours this sign-in. Anything else that goes wrong is worth trying again. */
export class RefusedRefresh extends Error {}

type Net = (url: string, init?: RequestInit) => Promise<Response>;
const global_: Net = (url, init) => fetch(url, init);

export async function discover(issuer: string, net: Net = global_): Promise<Metadata> {
  const response = await net(`${issuer.replace(/\/$/, "")}/.well-known/openid-configuration`);
  if (!response.ok) throw new Error("The sign-in server can't be reached.");
  const found = (await response.json()) as Metadata;
  if (found.issuer !== issuer) throw new Error("The sign-in server names another issuer.");
  return found;
}

const form = (fields: Record<string, string>): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/x-www-form-urlencoded" },
  body: new URLSearchParams(fields).toString(),
});

export async function refreshTokens(
  meta: Pick<Metadata, "token_endpoint">,
  clientId: string,
  refresh: string,
  net: Net = global_,
): Promise<TokenAnswer> {
  const response = await net(meta.token_endpoint, form({ grant_type: "refresh_token", refresh_token: refresh, client_id: clientId }));
  if (response.ok) return (await response.json()) as TokenAnswer;
  const said = (await response.json().catch(() => ({}))) as { error?: string };
  if (response.status < 500 && said.error === "invalid_grant") throw new RefusedRefresh("Signed out");
  throw new Error("The sign-in server can't be reached.");
}

export async function revokeToken(
  meta: Pick<Metadata, "revocation_endpoint">,
  clientId: string,
  refresh: string,
  net: Net = global_,
): Promise<void> {
  if (!meta.revocation_endpoint) return;
  // keepalive: a redirect often follows at once, and must not cancel this
  await net(meta.revocation_endpoint, { ...form({ token: refresh, token_type_hint: "refresh_token", client_id: clientId }), keepalive: true });
}

/** The ID token came straight from the token endpoint over TLS, so its signature isn't checked
 *  here; what it says about this sign-in is. Core checks the access token itself. */
export function checkIdToken(
  idToken: string | undefined,
  expected: { issuer: string; clientId: string; nonce: string; now?: number },
): { sub: string; authTime?: number } {
  const bad = new Error("The sign-in server's answer didn't check out.");
  const part = idToken?.split(".")[1];
  if (!part || !expected.nonce) throw bad;
  let claims: { iss?: string; aud?: string | string[]; sub?: string; exp?: number; nonce?: string; auth_time?: number };
  try {
    claims = JSON.parse(atob(part.replace(/-/g, "+").replace(/_/g, "/")));
  } catch {
    throw bad;
  }
  const now = (expected.now ?? Date.now()) / 1000;
  const forUs = Array.isArray(claims.aud) ? claims.aud.includes(expected.clientId) : claims.aud === expected.clientId;
  if (claims.iss !== expected.issuer || !forUs || claims.nonce !== expected.nonce) throw bad;
  if (typeof claims.exp !== "number" || claims.exp < now - 60 || !claims.sub) throw bad;
  return { sub: claims.sub, ...(typeof claims.auth_time === "number" && { authTime: claims.auth_time }) };
}

export type AuthConfig = { dev_login: boolean; issuer: string | null; client_id: string | null };

/** Core says who signs people in; the issuer says where. Read once, and again after a failure. */
export function signInServer(coreUrl: string, net: Net = global_) {
  let found: Promise<{ meta: Metadata; clientId: string }> | null = null;

  async function config(): Promise<AuthConfig> {
    const response = await net(`${coreUrl}/v1/auth/config`);
    if (!response.ok) throw new Error("Something went wrong on the server. Please try again.");
    return (await response.json()) as AuthConfig;
  }

  function server() {
    found ??= (async () => {
      const { issuer, client_id } = await config();
      if (!issuer || !client_id) throw new Error("Sign-in isn't set up on this server yet.");
      return { meta: await discover(issuer, net), clientId: client_id };
    })().catch((error) => {
      found = null;
      throw error;
    });
    return found;
  }

  return {
    config,
    server,
    refresh: async (token: string) => {
      const { meta, clientId } = await server();
      return refreshTokens(meta, clientId, token, net);
    },
    revoke: async (token: string) => {
      const { meta, clientId } = await server();
      await revokeToken(meta, clientId, token, net);
    },
  };
}

export const SCOPES = ["openid", "profile", "email", "offline_access"];

// Browser side of WebAuthn. The core builds the options and checks the answer; this file only talks to the browser.
export function passkeysSupported(): boolean {
  return typeof window !== "undefined" && "PublicKeyCredential" in window && !!navigator.credentials;
}

export async function createPasskey(options: Record<string, unknown>): Promise<Record<string, unknown>> {
  const cred = (await navigator.credentials.create({
    publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(options as never),
  })) as PublicKeyCredential | null;
  if (!cred) throw new Error("No passkey was created.");
  return cred.toJSON() as unknown as Record<string, unknown>;
}

export async function signWithPasskey(options: Record<string, unknown>): Promise<Record<string, unknown>> {
  const cred = (await navigator.credentials.get({
    publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(options as never),
  })) as PublicKeyCredential | null;
  if (!cred) throw new Error("No passkey was used.");
  return cred.toJSON() as unknown as Record<string, unknown>;
}

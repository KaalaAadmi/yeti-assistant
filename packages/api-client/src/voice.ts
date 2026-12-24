// The three voice routes. The audio goes to core and nowhere else; core keeps none of it.

import type { components } from "./schema";

type Deps = { baseUrl: string; fetchImpl?: typeof fetch };
export type VoiceState = components["schemas"]["VoiceState"];

const UNREACHED = "I can't reach YETI right now.";

async function reason(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
  return typeof body?.detail === "string" ? body.detail : "That didn't work. Please try again.";
}

/** null when core can't be reached, which is not the same as voice not being set up. */
export async function voiceState(devUser: string, { baseUrl, fetchImpl = fetch }: Deps): Promise<VoiceState | null> {
  try {
    const response = await fetchImpl(`${baseUrl}/v1/voice`, { headers: { "X-Dev-User": devUser } });
    return response.ok ? ((await response.json()) as VoiceState) : null;
  } catch {
    return null;
  }
}

/** `audio` is a Blob in the browser and a `File` from expo-file-system on the phone. */
export async function transcribe(devUser: string, audio: Blob, name: string, ms: number, { baseUrl, fetchImpl = fetch }: Deps): Promise<string> {
  const form = new FormData();
  form.append("audio", audio, name);
  form.append("duration_ms", String(Math.max(1, Math.round(ms))));
  let response: Response;
  try {
    response = await fetchImpl(`${baseUrl}/v1/voice/transcribe`, { method: "POST", headers: { "X-Dev-User": devUser }, body: form });
  } catch {
    throw new Error(UNREACHED);
  }
  if (!response.ok) throw new Error(await reason(response));
  return ((await response.json()) as { text: string }).text;
}

/** The reply as sound, or null: then the person reads it. */
export async function speak(devUser: string, text: string, { baseUrl, fetchImpl = fetch }: Deps): Promise<Response | null> {
  try {
    const response = await fetchImpl(`${baseUrl}/v1/voice/speak`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Dev-User": devUser },
      body: JSON.stringify({ text }),
    });
    return response.ok ? response : null;
  } catch {
    return null;
  }
}

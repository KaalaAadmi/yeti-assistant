/** Core's own words for why, when it sent any. */
export function detailOf(error: unknown, fallback: string): string {
  const detail = (error as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : fallback;
}

/** openapi-fetch does not throw when core refuses. Null when the write went through, else what to say. */
export async function refused(sent: Promise<{ response: Response; error?: unknown }>, fallback: string): Promise<string | null> {
  try {
    const { response, error } = await sent;
    return response.ok ? null : detailOf(error, fallback);
  } catch {
    return fallback;
  }
}

/** openapi-fetch does not throw when core refuses. Null when the write went through, else what to say. */
export async function refused(sent: Promise<{ response: Response; error?: unknown }>, fallback: string): Promise<string | null> {
  try {
    const { response, error } = await sent;
    if (response.ok) return null;
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    return typeof detail === "string" ? detail : fallback;
  } catch {
    return fallback;
  }
}

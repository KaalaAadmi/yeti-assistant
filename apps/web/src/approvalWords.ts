// What an approval says to a person: what it touches and what it does, in plain words. The server,
// the tool and the raw inputs are for "Details" only. A copy of packages/api-client/src/approvalWords.ts
// (the web app shares no packages); approvalWords.test.ts fails if the two drift apart.

export type StoredAction =
  | { server?: string; tool?: string; input?: Record<string, unknown>; device?: string }
  | null
  | undefined;

// core/yeti/gate.py adds this to a summary when YETI chose the action after reading something
const AFTER_READ = " (YETI chose this";

const sentence = (text: string) => (text ? text[0].toUpperCase() + text.slice(1) : text);

function nameOf(action: StoredAction): string | null {
  const name = action?.input?.name ?? action?.input?.entity ?? action?.input?.area;
  return typeof name === "string" && name.trim() ? sentence(name.trim()) : null;
}

/** The thing the action touches. Core says it ("front door lock"); else the name asked for. */
export function deviceOf(action: StoredAction): string | null {
  const said = action?.device?.trim();
  return said ? sentence(said) : nameOf(action);
}

/** A plain verb: the summary without the device and without the "YETI chose this" note. "Lock front door" is "Lock". */
export function verbOf(summary: string, action: StoredAction): string {
  const head = summary.split(AFTER_READ)[0].trim();
  const device = nameOf(action);
  if (!device) return head;
  const escaped = device.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const rest = head.replace(new RegExp(`(the\\s+)?${escaped}`, "i"), "").replace(/\s+/g, " ").trim();
  return rest ? sentence(rest) : head;
}

/** The folded "Details": the technical lines, for someone who wants them. */
export function detailsOf(action: StoredAction): string[] {
  if (!action) return [];
  const lines: string[] = [];
  if (action.server) lines.push(`Server: ${action.server}`);
  if (action.tool) lines.push(`Tool: ${action.tool}`);
  if (action.input && Object.keys(action.input).length > 0) lines.push(JSON.stringify(action.input, null, 2));
  return lines;
}

/** Who signs, said under the buttons. */
export const SIGNED_BY_PHONE = "Signed by: This iPhone · Secure Enclave";
export const SIGNED_BY_WEB = "Signed by: This browser · Passkey";

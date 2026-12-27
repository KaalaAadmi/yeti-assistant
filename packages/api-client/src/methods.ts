// The person's approval methods, as core lists them: their phones and their browsers' passkeys.
type Phone = { id: string; status: string; yours: boolean };
type Passkey = { id: string; status: string };

const active = (phones: Phone[], passkeys: Passkey[]) => [
  ...phones.filter((p) => p.yours && p.status === "active"),
  ...passkeys.filter((p) => p.status === "active"),
];

export const hasMethod = (phones: Phone[], passkeys: Passkey[]) => active(phones, passkeys).length > 0;

/** Removing `id` would leave nothing that can approve. */
export function isLastMethod(id: string, phones: Phone[], passkeys: Passkey[]): boolean {
  const left = active(phones, passkeys);
  return left.length === 1 && left[0].id === id;
}

export const LAST_METHOD =
  "This is your last way to approve. Without one, sensitive actions can't be approved until you sign in again and add one.";

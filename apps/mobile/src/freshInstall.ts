// iOS keeps the Keychain when an app is deleted, but not the app's files. No mark means a new
// install: whatever an earlier one left is cleared before anything reads it.
import { File, Paths } from "expo-file-system";
import * as SecureStore from "expo-secure-store";

import DeviceKey from "../modules/device-key";
import contract from "../modules/device-key/contract.json";

/** Everything the app keeps in the Keychain. A test holds this against the source. */
export const KEYCHAIN = ["yeti.session", "yeti.signed-out", "yeti.dev-user", "yeti.device-id", "yeti.push-token", "yeti.tap-to-talk"];

export async function forgetOldInstall(): Promise<void> {
  const mark = new File(Paths.document, "installed"); // not the cache, which iOS may empty
  if (mark.exists) return;
  await DeviceKey.deleteKey(contract.key_label);
  for (const key of KEYCHAIN) await SecureStore.deleteItemAsync(key);
  mark.create(); // only once everything is gone
}

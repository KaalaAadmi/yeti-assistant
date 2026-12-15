/** Codes the native module throws. Both platforms use the same ones. */
export type DeviceKeyErrorCode = "NeedsRealDevice" | "KeyGone" | "Cancelled" | "KeyFailed";

export interface DeviceKeyApi {
  /** False on the iOS Simulator. */
  isSecureHardwareAvailable(): boolean;
  /** Makes a hardware key (replacing any with this label). Returns the public key, base64url. Throws NeedsRealDevice in the Simulator. */
  createKey(label: string): Promise<string>;
  /** Signs the UTF-8 message after Face ID or fingerprint. Returns an ECDSA P-256 SHA-256 DER signature, base64url. */
  sign(label: string, message: string): Promise<string>;
  deleteKey(label: string): Promise<void>;
}

import type { DeviceKeyApi } from "./DeviceKey.types";

// The web build has no hardware key. Approvals happen with a passkey there.
const unsupported = () => Promise.reject(Object.assign(new Error("Approvals need a real iPhone."), { code: "NeedsRealDevice" }));

const web: DeviceKeyApi = {
  isSecureHardwareAvailable: () => false,
  createKey: unsupported,
  sign: unsupported,
  deleteKey: () => Promise.resolve(),
};

export default web;

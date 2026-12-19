import { requireNativeModule } from "expo";

import type { DeviceKeyApi } from "./DeviceKey.types";

const native = requireNativeModule<DeviceKeyApi & import("expo").NativeModule>("DeviceKey");

// ponytail: a stand-in key so the Simulator can show the approved and rejected screens against e2e/fake_core.py.
// Off unless a development bundle is started with EXPO_PUBLIC_SIMULATOR_KEY=1. `__DEV__` is false in a release
// build, so Metro strips this branch there. Its signatures are not real: core would refuse them.
const stand_in: DeviceKeyApi = {
  isSecureHardwareAvailable: () => true,
  createKey: async () => "c2ltdWxhdG9yLWtleQ",
  sign: async () => "c2ltdWxhdGVk",
  deleteKey: async () => {},
};

export default __DEV__ && process.env.EXPO_PUBLIC_SIMULATOR_KEY === "1" ? stand_in : native;

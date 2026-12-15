import { requireNativeModule } from "expo";

import type { DeviceKeyApi } from "./DeviceKey.types";

export default requireNativeModule<DeviceKeyApi & import("expo").NativeModule>("DeviceKey");

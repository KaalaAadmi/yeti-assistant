// Nothing here touches a device, the network or Apple. Native modules are faked.
jest.mock("expo-secure-store", () => {
  const store = new Map<string, string>();
  return {
    getItemAsync: jest.fn(async (k: string) => store.get(k) ?? null),
    setItemAsync: jest.fn(async (k: string, v: string) => void store.set(k, v)),
    deleteItemAsync: jest.fn(async (k: string) => void store.delete(k)),
    __store: store,
  };
});
jest.mock("expo-haptics", () => ({
  impactAsync: jest.fn(),
  notificationAsync: jest.fn(),
  ImpactFeedbackStyle: { Light: "light" },
  NotificationFeedbackType: { Success: "success", Warning: "warning" },
}));
jest.mock("../modules/device-key", () => ({
  __esModule: true,
  default: {
    isSecureHardwareAvailable: jest.fn(() => true),
    createKey: jest.fn(async () => "PUBLICKEY"),
    sign: jest.fn(async () => "SIGNATURE"),
    deleteKey: jest.fn(async () => undefined),
  },
}));
// The orb is a DOM component. In tests it is a plain View carrying the state.
jest.mock("../src/orb-dom", () => {
  const { View } = require("react-native");
  return { __esModule: true, default: ({ state }: { state: string }) => <View testID={`orb-${state}`} /> };
});
jest.mock("react-native-reanimated", () => require("./reanimatedFake"));
// expo/fetch is the streaming fetch. In tests it forwards to whatever fake core the test installed.
jest.mock("expo/fetch", () => ({ fetch: (...a: Parameters<typeof fetch>) => global.fetch(...a) }));

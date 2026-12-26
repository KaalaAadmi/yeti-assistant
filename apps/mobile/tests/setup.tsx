// Nothing here touches a device, the network or Apple. Native modules are faked.
// The first screen a test opens is loaded then, not before: on a busy Mac that takes longer than the
// default 1 s that `findBy…` and `waitFor` allow.
require("@testing-library/react-native").configure({ asyncUtilTimeout: 10000 });
jest.mock("expo-secure-store", () => {
  const store = new Map<string, string>();
  return {
    getItemAsync: jest.fn(async (k: string) => store.get(k) ?? null),
    setItemAsync: jest.fn(async (k: string, v: string) => void store.set(k, v)),
    deleteItemAsync: jest.fn(async (k: string) => void store.delete(k)),
    __store: store,
    WHEN_UNLOCKED_THIS_DEVICE_ONLY: "unlocked-this-device",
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
jest.mock("react-native-reanimated", () => require("./reanimatedFake"));
// Gestures are native. The root view is a plain View under Jest.
jest.mock("react-native-gesture-handler", () => ({ GestureHandlerRootView: require("react-native").View }));
// expo/fetch is the streaming fetch. In tests it forwards to whatever fake core the test installed.
jest.mock("expo/fetch", () => ({ fetch: (...a: Parameters<typeof fetch>) => global.fetch(...a) }));
// Notifications: nothing reaches Apple. `__state` holds what iOS would answer and the APNs token.
jest.mock("expo-notifications", () => {
  const state = { granted: false, token: "APNS-TOKEN-1", listeners: [] as unknown[], last: null as unknown };
  return {
    __state: state,
    DEFAULT_ACTION_IDENTIFIER: "expo.modules.notifications.actions.DEFAULT",
    getPermissionsAsync: jest.fn(async () => ({ granted: state.granted })),
    requestPermissionsAsync: jest.fn(async () => ({ granted: (state.granted = true) })),
    getDevicePushTokenAsync: jest.fn(async () => ({ type: "ios", data: state.token })),
    addPushTokenListener: jest.fn(() => ({ remove: jest.fn() })),
    addNotificationResponseReceivedListener: jest.fn((fn) => (state.listeners.push(fn), { remove: jest.fn() })),
    getLastNotificationResponse: jest.fn(() => state.last),
    clearLastNotificationResponse: jest.fn(),
    setNotificationCategoryAsync: jest.fn(async () => ({})),
    setNotificationHandler: jest.fn(),
    setBadgeCountAsync: jest.fn(async () => true),
    unregisterForNotificationsAsync: jest.fn(async () => {}),
  };
});
// The recorder and the player are native. tests/talk.test.tsx brings its own, which it can watch.
jest.mock("expo-audio", () => ({
  RecordingPresets: { HIGH_QUALITY: {} },
  useAudioRecorder: () => ({}),
  createAudioPlayer: jest.fn(),
  getRecordingPermissionsAsync: jest.fn(),
  requestRecordingPermissionsAsync: jest.fn(),
  setAudioModeAsync: jest.fn(async () => {}),
}));
// every test's install is an old one: tests/signIn.test.tsx runs the real check
jest.mock("../src/freshInstall", () => ({ forgetOldInstall: jest.fn(async () => {}) }));

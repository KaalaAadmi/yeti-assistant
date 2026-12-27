// Push on the iPhone, straight from Apple. A push carries only a fixed line, the notice id, the kind
// and the badge, so everything else is fetched from core after the person opens the app.
//
// Buttons: the expo-notifications types say a button with `opensAppToForeground: false` does NOT call
// the response listener when the app was killed (build/Notifications.types.d.ts, NotificationAction).
// So a button cannot run its action reliably without the app. Every button opens the app and the
// action runs there (`handleResponse`). All buttons need the phone unlocked (`isAuthenticationRequired`).
import * as Notifications from "expo-notifications";
import * as SecureStore from "expo-secure-store";
import type { createApi } from "@yeti/api-client";

import spec from "./notice-actions.json";
import { DEVICE_ID } from "./session";

type Api = ReturnType<typeof createApi>;
export const PUSH_TOKEN = "yeti.push-token";
/** These go to the approvals tab: the notice id is the approval id, and a tap opens its sheet. */
export const APPROVAL_KINDS = ["approval", "approval_needed", "add_device"];
export const FIXED_LINES = spec.lines as Record<string, string>;
export const CATEGORY_ACTIONS = spec.categories as unknown as Record<string, [string, string][]>;

export async function registerCategories(): Promise<void> {
  for (const [id, actions] of Object.entries(CATEGORY_ACTIONS)) {
    await Notifications.setNotificationCategoryAsync(
      id,
      actions.map(([identifier, buttonTitle]) => ({
        identifier,
        buttonTitle,
        options: { isAuthenticationRequired: true, opensAppToForeground: true },
      })),
    );
  }
}

/** In the foreground the app shows its own notice (InAppNotices), never the system banner. */
export function showNoticesInApp() {
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowBanner: false, shouldShowList: false, shouldPlaySound: false, shouldSetBadge: true }),
  });
}

export const notificationsAllowed = async () => (await Notifications.getPermissionsAsync()).granted;

/** Asks iOS. Call this only after our own "Turn on notices" screen. */
export async function askForNotices(): Promise<boolean> {
  const { granted } = await Notifications.requestPermissionsAsync();
  return granted;
}

/** Sends this phone's native APNs token when it changed. Not an Expo push token: core talks to Apple itself. */
export async function syncPushToken(api: Api): Promise<void> {
  const deviceId = await SecureStore.getItemAsync(DEVICE_ID);
  if (!deviceId || !(await notificationsAllowed())) return;
  const { data: token } = await Notifications.getDevicePushTokenAsync();
  // remembered with the device it went to: a phone registered again has a new row with no token
  const sent = `${deviceId}:${token}`;
  if (typeof token !== "string" || sent === (await SecureStore.getItemAsync(PUSH_TOKEN))) return;
  const res = await api.PUT("/v1/devices/{device_id}/push-token", { params: { path: { device_id: deviceId } }, body: { token } });
  if (res.response.ok) await SecureStore.setItemAsync(PUSH_TOKEN, sent);
}

/** At sign-out: core stops pushing to this phone. Errors are ignored: the key is deleted next anyway. */
export async function clearPushToken(api: Api): Promise<void> {
  const deviceId = await SecureStore.getItemAsync(DEVICE_ID);
  await SecureStore.deleteItemAsync(PUSH_TOKEN).catch(() => {});
  await Notifications.setBadgeCountAsync(0).catch(() => {});
  if (deviceId) await api.DELETE("/v1/devices/{device_id}/push-token", { params: { path: { device_id: deviceId } } }).catch(() => {});
}

type Router = { push: (href: never) => void };
type Notice = { notice_id?: string; kind?: string };

const complete = (n: unknown): n is Required<Notice> => {
  const { notice_id, kind } = (n ?? {}) as Notice;
  return typeof notice_id === "string" && !!notice_id && typeof kind === "string" && !!kind;
};

/** Which notice a tap is about. iOS may hand it over as `content.data`, or only as the raw APNs payload
 * in `trigger.payload` (where core's `body` sits beside `aps`). Look in `content.data` first. */
export function noticeOf(response: Notifications.NotificationResponse): Required<Notice> | null {
  const { content, trigger } = response.notification.request;
  const payload = trigger && "payload" in trigger ? (trigger.payload as Record<string, unknown> | undefined) : undefined;
  return [content.data, payload?.body, payload].find(complete) ?? null;
}

/** A tap opens the right place. A button runs its action, because the app is open now. */
export async function handleResponse(response: Notifications.NotificationResponse, api: Api, router: Router): Promise<void> {
  const notice = noticeOf(response);
  if (!notice) return;
  const { notice_id, kind } = notice;
  if (response.actionIdentifier === Notifications.DEFAULT_ACTION_IDENTIFIER) {
    router.push((APPROVAL_KINDS.includes(kind) ? `/approvals?open=${notice_id}` : `/notice?id=${notice_id}&kind=${kind}`) as never);
    return;
  }
  await api.POST("/v1/notices/{notice_id}/actions/{action}", { params: { path: { notice_id, action: response.actionIdentifier } } }).catch(() => {});
}

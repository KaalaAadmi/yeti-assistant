// The one place the app listens to the system: a tap or a button, a token that changed, and the
// number on the app icon. Mounted once, inside the session.
import * as Notifications from "expo-notifications";
import { useRouter } from "expo-router";
import { useEffect } from "react";

import { handleResponse, registerCategories, showNoticesInApp, syncPushToken } from "./push";
import { useSession } from "./session";
import { useApprovalCount } from "./useApprovalCount";

export function PushBridge() {
  const { me, api } = useSession();
  const router = useRouter();
  const waiting = useApprovalCount();

  useEffect(() => {
    showNoticesInApp();
    void registerCategories();
  }, []);

  useEffect(() => {
    if (!me) return;
    void syncPushToken(api).catch(() => {});
    const changed = Notifications.addPushTokenListener(() => void syncPushToken(api).catch(() => {}));
    const tapped = Notifications.addNotificationResponseReceivedListener((r) => void handleResponse(r, api, router));
    // a notification that launched the app from killed
    const last = Notifications.getLastNotificationResponse();
    if (last) {
      void handleResponse(last, api, router);
      Notifications.clearLastNotificationResponse();
    }
    return () => {
      changed.remove();
      tapped.remove();
    };
  }, [me, api, router]);

  // the app icon shows the same number as the Approvals tab
  useEffect(() => {
    if (me) void Notifications.setBadgeCountAsync(waiting).catch(() => {});
  }, [me, waiting]);

  return null;
}

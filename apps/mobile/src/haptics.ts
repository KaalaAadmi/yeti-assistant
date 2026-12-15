// A light tick when a tool step finishes, success after an approval, warning after a reject or a failure.
// Ordinary taps get nothing.
import * as Haptics from "expo-haptics";

export const tick = () => void Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
export const success = () => void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
export const warning = () => void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Warning);

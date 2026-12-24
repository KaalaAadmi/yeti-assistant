import { useRouter } from "expo-router";
import { Check, X } from "lucide-react-native";
import { useEffect, useRef, useState } from "react";
import { AccessibilityInfo, AppState, Pressable, ScrollView, Text, useWindowDimensions, View } from "react-native";
import Animated from "react-native-reanimated";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { LiveEvent } from "@yeti/api-client";

import { useLive } from "./live";
import { rise, useReduceMotion } from "./motion";
import { Orb, type OrbState } from "./Orb";
import { useSession } from "./session";
import { color, radius, space, ty } from "./theme";
import { Button } from "./ui";

type Choice = Extract<LiveEvent, { type: "routine.notice" }>["buttons"][number];
type Notice = { key: string; title: string; subtitle: string; orb: OrbState } & (
  | { kind: "due" | "request"; reminder_id: string }
  | { kind: "notice"; day: string; says: string; buttons: Choice[] }
  | { kind: "approval"; approval_id: string }
  | { kind: "done" }
);

function noticeOf(e: LiveEvent | { type: "answered" }, key: string): Notice | null {
  switch (e.type) {
    case "reminder.due":
      return { key, kind: "due", reminder_id: e.reminder_id, title: e.text, subtitle: "Reminder", orb: "waiting" };
    case "timer.done":
      return { key, kind: "done", title: e.text, subtitle: "Timer done", orb: "done" };
    case "reminder.requested":
      return { key, kind: "request", reminder_id: e.reminder_id, title: `${e.from} asks you to accept a reminder`, subtitle: "Reminder request", orb: "waiting" };
    case "media.available":
      return { key, kind: "done", title: `${e.title} is ready`, subtitle: "Media", orb: "done" };
    case "routine.notice":
      return { key, kind: "notice", day: e.day, says: e.kind, buttons: e.buttons, title: e.text, subtitle: "YETI", orb: "idle" };
    case "approval.created":
      return { key, kind: "approval", approval_id: e.approval_id, title: e.summary, subtitle: "Waiting for your approval", orb: "waiting" };
    default:
      return null;
  }
}

/** What arrives while the app is open, with its buttons, as the web's toasts. The system shows no banner then. */
export function InAppNotices() {
  const { api, me } = useSession();
  const { on, changed } = useLive();
  const { height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const router = useRouter();
  const reduce = useReduceMotion();
  const [notices, setNotices] = useState<Notice[]>([]);
  const [problem, setProblem] = useState(false);
  const count = useRef(0);

  const who = me ? `${me.role} ${me.name}` : "";
  useEffect(() => {
    setNotices([]); // one person's notices are never shown to the next
    setProblem(false);
  }, [who]);

  useEffect(
    () =>
      on((e) => {
        if (e.type === "approval.decided") return setNotices((all) => all.filter((n) => !(n.kind === "approval" && n.approval_id === e.approval_id)));
        // Away from the app, the system's own notification says it: showing it here too would say it twice.
        if (AppState.currentState === "background") return;
        const notice = noticeOf(e, `n${++count.current}`);
        if (!notice) return;
        setNotices((all) => [...all, notice]);
        AccessibilityInfo.announceForAccessibility(`${notice.subtitle}: ${notice.title}`);
      }),
    [on],
  );

  const dismiss = (key: string) => {
    setProblem(false);
    setNotices((all) => all.filter((n) => n.key !== key));
  };

  const answer = async (key: string, send: () => Promise<{ response: { ok: boolean } }>) => {
    const fail = () => {
      setProblem(true);
      AccessibilityInfo.announceForAccessibility("That didn’t work. Please try again.");
    };
    try {
      if (!(await send()).response.ok) return fail();
    } catch {
      return fail();
    }
    dismiss(key);
    changed();
  };
  const act = (key: string, reminder_id: string, action: "done" | "snooze" | "accept" | "decline") =>
    void answer(key, () => api.PATCH("/v1/reminders/{reminder_id}", { params: { path: { reminder_id } }, body: { action } }));
  // The 19:00 question is about what happened, so it records `actual`. The others plan the day.
  const choose = (key: string, day: string, says: string, value: Choice["value"]) =>
    void answer(key, () => api.PUT("/v1/office-days/{day}", { params: { path: { day } }, body: says === "evening_check" ? { actual: value } : { planned: value } }));

  if (notices.length === 0) return null;

  return (
    <ScrollView
      testID="notices"
      style={{ position: "absolute", top: insets.top + space[2], left: space[3], right: space[3], zIndex: 9999, maxHeight: height * 0.75, flexGrow: 0 }}
      contentContainerStyle={{ gap: space[2] }}
    >
      {problem && (
        <Text accessibilityRole="alert" style={[ty.small, { backgroundColor: color.state.dangerSubtle, padding: space[3], borderRadius: radius.card }]}>
          That didn’t work. Please try again.
        </Text>
      )}
      {notices.map((n) => (
        <Animated.View
          key={n.key}
          entering={rise(reduce)}
          accessibilityLiveRegion="polite"
          style={{ padding: space[4], gap: space[3], borderRadius: radius.bubble, backgroundColor: color.surface.elevated, borderWidth: 1, borderColor: color.border.subtle }}
        >
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
            <Orb state={n.orb} size={28} />
            <View style={{ flex: 1 }}>
              <Text style={ty.h3}>{n.title}</Text>
              <Text style={ty.small}>{n.subtitle}</Text>
            </View>
            <Pressable accessibilityRole="button" accessibilityLabel="Dismiss" hitSlop={12} onPress={() => dismiss(n.key)}>
              <X size={18} color={color.text.muted} strokeWidth={1.75} />
            </Pressable>
          </View>

          {n.kind !== "done" && (n.kind !== "notice" || n.buttons.length > 0) && (
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2], paddingLeft: space[7] }}>
              {n.kind === "due" && (
                <>
                  <Button title="Done" icon={Check} onPress={() => act(n.key, n.reminder_id, "done")} />
                  <Button title="Snooze" tone="secondary" onPress={() => act(n.key, n.reminder_id, "snooze")} />
                </>
              )}
              {n.kind === "request" && (
                <>
                  <Button title="Accept" onPress={() => act(n.key, n.reminder_id, "accept")} />
                  <Button title="Decline" tone="secondary" onPress={() => act(n.key, n.reminder_id, "decline")} />
                </>
              )}
              {n.kind === "notice" && n.buttons.map((b) => <Button key={b.value} title={b.label} tone="secondary" onPress={() => choose(n.key, n.day, n.says, b.value)} />)}
              {n.kind === "approval" && (
                <Button
                  title="View approval"
                  onPress={() => {
                    dismiss(n.key);
                    router.push("/approvals");
                  }}
                />
              )}
            </View>
          )}
        </Animated.View>
      ))}
    </ScrollView>
  );
}

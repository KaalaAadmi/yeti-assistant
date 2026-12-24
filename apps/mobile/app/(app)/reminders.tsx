import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";
import { type components, dublinDay, reminderWhen } from "@yeti/api-client";
import { Bell, Check, ChevronLeft, Clock, Plus, Trash2, X } from "lucide-react-native";

import { useLive } from "../../src/live";
import { refused } from "../../src/refused";
import { useSession } from "../../src/session";
import { color, family, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Reminder = components["schemas"]["ReminderOut"];

type Timer = components["schemas"]["TimerOut"];

export default function Reminders() {
  const { api } = useSession();
  const router = useRouter();
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [timers, setTimers] = useState<Timer[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [newText, setNewText] = useState("");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("");
  const { on } = useLive();
  const [creating, setCreating] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [remRes, timRes] = await Promise.all([
        api.GET("/v1/reminders"),
        api.GET("/v1/timers"),
      ]);
      if (remRes.data) setReminders(remRes.data);
      if (timRes.data) setTimers(timRes.data);
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again
  useEffect(() => on((e) => (e.type.startsWith("reminder.") || e.type === "timer.done" || e.type === "answered") && void load()), [on, load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  // shows why core refused, then what is really there
  const write = async (sent: Parameters<typeof refused>[0], fallback: string) => {
    const problem = await refused(sent, fallback);
    setNote(problem);
    void load();
    return !problem;
  };

  // The day and time are Dublin's wall clock, sent as they are: core reads a bare time as Dublin's.
  const addReminder = async () => {
    if (!newText.trim()) return;
    const when = `${day.trim()}T${time.trim().padStart(5, "0")}`;
    if (await write(api.POST("/v1/reminders", { body: { text: newText.trim(), when } }), "I couldn't set that. Check the day and time.")) {
      setNewText("");
      setTime("");
      setCreating(false);
    }
  };

  const act = (id: string, action: "done" | "snooze") =>
    void write(api.PATCH("/v1/reminders/{reminder_id}", { params: { path: { reminder_id: id } }, body: { action } }), "Could not change that reminder.");
  const cancelReminder = (id: string) =>
    void write(api.DELETE("/v1/reminders/{reminder_id}", { params: { path: { reminder_id: id } } }), "Could not cancel reminder.");
  const cancelTimer = (id: string) =>
    void write(api.DELETE("/v1/timers/{timer_id}", { params: { path: { timer_id: id } } }), "Could not cancel timer.");

  const formatSeconds = (sec: number) => {
    sec = Math.max(0, sec);
    const m = Math.floor(sec / 60);
    const s = sec % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };

  const shown = reminders.filter((r) => ["scheduled", "snoozed", "pending_accept", "delivered"].includes(r.status));
  const waiting = shown.filter((r) => r.status !== "delivered");
  const groups: [string, Reminder[]][] = [
    ["TODAY & UPCOMING", waiting.filter((r) => !r.place && !r.repeats)],
    ["REPEATING", waiting.filter((r) => !r.place && r.repeats)],
    ["PLACES", waiting.filter((r) => r.place)],
    ["WENT OFF", shown.filter((r) => r.status === "delivered")],
  ];
  const row = (r: Reminder) => {
              const isDone = r.status === "done";
              return (
                <View
                  key={r.id}
                  style={{
                    flexDirection: "row",
                    alignItems: "center",
                    gap: space[3],
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    paddingHorizontal: space[4],
                    paddingVertical: space[3],
                  }}
                >
                  <Pressable
                    accessibilityRole="checkbox"
                    accessibilityLabel={r.text}
                    accessibilityState={{ checked: isDone }}
                    onPress={() => act(r.id, "done")}
                    style={{
                      width: 24,
                      height: 24,
                      borderRadius: radius.sm,
                      borderWidth: 1.5,
                      borderColor: isDone ? color.accent.primary : color.border.strong,
                      backgroundColor: isDone ? color.accent.primary : "transparent",
                      alignItems: "center",
                      justifyContent: "center",
                    }}
                  >
                    {isDone && <Check size={16} color={color.text.onAccent} strokeWidth={2.5} />}
                  </Pressable>
                  <View style={{ flex: 1 }}>
                    <Text
                      style={[
                        ty.body,
                        {
                          color: isDone ? color.text.muted : color.text.primary,
                          textDecorationLine: isDone ? "line-through" : "none",
                        },
                      ]}
                    >
                      {r.text}
                    </Text>
                    <Text style={ty.caption}>
                      {[r.status === "delivered" && r.delivered_at ? `Went off ${reminderWhen({ ...r, place: null, repeats: false, due_at: r.delivered_at })}` : reminderWhen(r), r.repeats && "Repeats", r.for_house && "Shared", r.status === "snoozed" && "Snoozed", r.status === "pending_accept" && "Waiting to be accepted"].filter(Boolean).join(" · ")}
                    </Text>
                  </View>
                  {r.status === "delivered" && r.mine && (
                    <Pressable accessibilityRole="button" accessibilityLabel={`Snooze ${r.text}`} hitSlop={12} onPress={() => act(r.id, "snooze")}>
                      <Text style={[ty.small, { color: color.accent.text }]}>Snooze</Text>
                    </Pressable>
                  )}
                  <IconButton
                    icon={Trash2}
                    label={`Cancel ${r.text}`}
                    size={18}
                    tint={color.text.muted}
                    onPress={() => cancelReminder(r.id)}
                  />
                </View>
              );
  };

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center" }]} accessibilityRole="header">Reminders</Text>
        <IconButton icon={Plus} label="New reminder" tint={color.accent.text} onPress={() => { if (!creating) setDay(dublinDay()); setCreating(!creating); }} />
      </View>

      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
        keyboardShouldPersistTaps="handled"
      >
        <Text style={ty.h1} accessibilityRole="header">Reminders</Text>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {creating && (
          <View style={{ gap: space[2], backgroundColor: color.surface.card, padding: space[4], borderRadius: radius.card, borderWidth: 1, borderColor: color.accent.primary }}>
            <Text style={ty.caption}>NEW REMINDER</Text>
            <TextInput
              accessibilityLabel="Reminder text"
              placeholder="What do you want to be reminded about?"
              placeholderTextColor={color.text.muted}
              value={newText}
              onChangeText={setNewText}
              style={[ty.body, { minHeight: 44, borderBottomWidth: 1, borderBottomColor: color.border.strong, color: color.text.primary }]}
              autoFocus
            />
            <View style={{ flexDirection: "row", gap: space[3] }}>
              {([["Day", day, setDay, "2026-03-30"], ["Time", time, setTime, "18:00"]] as const).map(([label, value, set, hint]) => (
                <TextInput
                  key={label}
                  accessibilityLabel={label}
                  placeholder={hint}
                  placeholderTextColor={color.text.muted}
                  value={value}
                  onChangeText={set}
                  keyboardType="numbers-and-punctuation"
                  style={[ty.body, { flex: 1, minHeight: 44, borderBottomWidth: 1, borderBottomColor: color.border.strong, color: color.text.primary }]}
                />
              ))}
            </View>
            <View style={{ flexDirection: "row", gap: space[2], justifyContent: "flex-end", marginTop: space[2] }}>
              <Button title="Cancel" tone="ghost" onPress={() => setCreating(false)} />
              <Button title="Add" onPress={() => void addReminder()} />
            </View>
          </View>
        )}

        {/* Timers */}
        {timers.length > 0 && (
          <View style={{ gap: space[2] }}>
            <Text style={ty.caption}>TIMERS</Text>
            {timers.map((t) => {
              const secondsLeft = Math.round((new Date(t.due_at).getTime() - Date.now()) / 1000);
              return (
                <View
                  key={t.id}
                  style={{
                    backgroundColor: color.surface.card,
                    borderRadius: radius.card,
                    borderWidth: 1,
                    borderColor: color.border.subtle,
                    padding: space[4],
                    gap: space[2],
                  }}
                >
                  <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: space[2] }}>
                      <Clock size={18} color={color.accent.text} strokeWidth={1.75} />
                      <Text style={ty.bodyMedium}>Timer · {t.label}</Text>
                    </View>
                    <Pressable accessibilityRole="button" accessibilityLabel={`Cancel timer ${t.label}`} onPress={() => cancelTimer(t.id)}>
                      <Text style={[ty.small, { color: color.accent.text }]}>Cancel</Text>
                    </Pressable>
                  </View>
                  <Text style={[ty.display, { color: color.accent.text }]}>
                    {formatSeconds(secondsLeft)}
                  </Text>
                  {t.seconds > 0 && (
                    <View style={{ height: 6, borderRadius: 3, backgroundColor: color.bg.raised, overflow: "hidden" }}>
                      <View
                        testID="timer-progress"
                        style={{
                          width: `${Math.round(Math.min(1, Math.max(0, 1 - secondsLeft / t.seconds)) * 100)}%`,
                          height: "100%",
                          backgroundColor: color.accent.primary,
                        }}
                      />
                    </View>
                  )}
                </View>
              );
            })}
          </View>
        )}

        {loading && reminders.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center" }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
          </View>
        ) : shown.length === 0 ? (
          <Text style={[ty.muted, { textAlign: "center", paddingVertical: space[4] }]}>Nothing is waiting.</Text>
        ) : (
          groups.map(
            ([title, rows]) =>
              rows.length > 0 && (
                <View key={title} style={{ gap: space[2] }}>
                  <Text style={ty.caption} accessibilityRole="header">{title}</Text>
                  {rows.map(row)}
                </View>
              ),
          )
        )}
      </ScrollView>
    </Screen>
  );
}

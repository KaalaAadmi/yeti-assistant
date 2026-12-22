import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import {
  Bell,
  Bus,
  Check,
  CloudRain,
  Gift,
  Sun,
} from "lucide-react-native";

import { type OutfitData, OutfitView } from "../../src/OutfitView";
import { useSession } from "../../src/session";
import { color, family, radius, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

type TodayData = {
  brief: {
    text?: string;
    leave_by?: string;
    legs?: string[];
    weather?: string;
    weather_sub?: string;
    running_late?: boolean;
    late_summary?: string;
    next_bus?: string;
    late_arrive?: string;
  } | null;
  leave_by: string | null;
  outfit?: OutfitData | null;
  office_week: {
    week_start?: string;
    days?: { day: string; planned: string | null; actual: string | null }[];
    done?: number;
    target?: number;
  };
  reminders: (string | { id?: string; title?: string; text?: string; due_time?: string })[];
  shopping_open: number;
};

const DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

export default function Today() {
  const { api } = useSession();
  const [data, setData] = useState<TodayData | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [tomorrowChoice, setTomorrowChoice] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/today");
      if (res.data) {
        setData(res.data);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const makeBrief = async () => {
    setLoading(true);
    try {
      const res = await api.POST("/v1/today/brief");
      if (res.data) {
        setData(res.data);
      }
    } catch {
      setNote("Could not make brief.");
    } finally {
      setLoading(false);
    }
  };

  const setTomorrow = async (choice: "office" | "home" | "off") => {
    setTomorrowChoice(choice);
    const tomorrow = new Date();
    tomorrow.setDate(tomorrow.getDate() + 1);
    const dayStr = tomorrow.toISOString().slice(0, 10);
    try {
      await api.PUT("/v1/office-days/{day}", {
        params: { path: { day: dayStr } },
        body: { planned: choice },
      });
      void load();
    } catch {
      setNote("Could not save tomorrow's plan.");
    }
  };

  const markDayOff = async () => {
    const todayStr = new Date().toISOString().slice(0, 10);
    try {
      await api.PUT("/v1/office-days/{day}", {
        params: { path: { day: todayStr } },
        body: { planned: "off", actual: "off" },
      });
      void load();
    } catch {
      setNote("Could not mark day off.");
    }
  };

  const now = new Date();
  const hours = now.getHours();
  const greeting = hours < 12 ? "Good morning" : hours < 18 ? "Good afternoon" : "Good evening";
  const dateFormatted = now.toLocaleDateString("en-IE", { weekday: "long", day: "numeric", month: "long" });

  const isOfficeDay = data?.office_week?.days?.some(
    (d) => d.day === now.toISOString().slice(0, 10) && (d.actual === "office" || d.planned === "office")
  );

  const subtitle = `${dateFormatted}${isOfficeDay ? " · office day" : ""}`;

  return (
    <Screen>
      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <View style={{ gap: space[1], paddingTop: space[2] }}>
          <Text style={ty.h1} accessibilityRole="header">{greeting}</Text>
          <Text style={ty.muted}>{subtitle}</Text>
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading && !data ? (
          <View style={{ paddingVertical: space[8], alignItems: "center", gap: space[3] }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
            <Text style={ty.muted}>Loading today...</Text>
          </View>
        ) : (
          <>
            {/* Running late card or Leave by */}
            {data?.brief?.running_late ? (
              <View
                style={{
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  borderWidth: 1,
                  borderColor: color.state.warning,
                  padding: space[4],
                  gap: space[3],
                }}
              >
                <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                  <View style={{ width: 14, height: 14, borderRadius: radius.full, backgroundColor: color.state.warning }} />
                  <View style={{ flex: 1 }}>
                    <Text style={[ty.h3, { color: color.text.primary }]}>You’re running late</Text>
                    <Text style={ty.small}>{data.brief.late_summary ?? "Getting ready plus the journey misses your schedule."}</Text>
                  </View>
                </View>
                {data.brief.next_bus && (
                  <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                    <Text style={ty.muted}>Next bus that works</Text>
                    <Text style={ty.bodyMedium}>{data.brief.next_bus}</Text>
                  </View>
                )}
                {data.brief.late_arrive && (
                  <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                    <Text style={ty.muted}>You’d arrive</Text>
                    <Text style={ty.bodyMedium}>{data.brief.late_arrive}</Text>
                  </View>
                )}
              </View>
            ) : data?.leave_by ? (
              <View
                style={{
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  borderWidth: 1,
                  borderColor: color.border.subtle,
                  padding: space[4],
                  gap: space[2],
                }}
              >
                <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                  <Bus size={22} color={color.accent.text} strokeWidth={1.75} />
                  <Text style={ty.muted}>Leave by</Text>
                  <Text style={[ty.display, { color: color.accent.text }]}>
                    {data.leave_by}
                  </Text>
                  <View style={{ flex: 1 }} />
                  <View
                    style={{
                      flexDirection: "row",
                      alignItems: "center",
                      gap: 4,
                      paddingHorizontal: space[2],
                      paddingVertical: 3,
                      borderRadius: radius.full,
                      backgroundColor: color.state.successSubtle,
                    }}
                  >
                    <Check size={12} color={color.state.success} strokeWidth={2.5} />
                    <Text style={[ty.caption, { color: color.state.success }]}>Live</Text>
                  </View>
                </View>
                {data.brief?.legs && data.brief.legs.length > 0 ? (
                  <Text style={[ty.code, { color: color.text.secondary }]}>
                    {data.brief.legs.join("\n")}
                  </Text>
                ) : null}
              </View>
            ) : null}

            {data?.outfit ? <OutfitView outfit={data.outfit} /> : null}

            {/* Office Week */}
            {data?.office_week ? (
              <View
                style={{
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  borderWidth: 1,
                  borderColor: color.border.subtle,
                  padding: space[4],
                  gap: space[3],
                }}
              >
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                  <Text style={ty.h3} accessibilityRole="header">
                    Office week · {data.office_week.done ?? 0} of {data.office_week.target ?? 3}
                  </Text>
                  <Pressable accessibilityRole="button" accessibilityLabel="Mark a day off" onPress={() => void markDayOff()}>
                    <Text style={[ty.small, { color: color.accent.text }]}>Mark a day off</Text>
                  </Pressable>
                </View>
                <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                  {(data.office_week.days ?? []).map((d, i) => {
                    const isDone = d.actual === "office";
                    const isToday = d.day === now.toISOString().slice(0, 10);
                    return (
                      <View key={d.day} style={{ alignItems: "center", gap: 4 }}>
                        <View
                          style={{
                            width: 32,
                            height: 32,
                            borderRadius: radius.full,
                            backgroundColor: isDone ? color.accent.primary : isToday ? color.bg.raised : "transparent",
                            borderColor: isDone ? color.accent.primary : isToday ? color.accent.primary : color.border.subtle,
                            borderWidth: 1,
                            alignItems: "center",
                            justifyContent: "center",
                          }}
                        >
                          {isDone ? (
                            <Check size={14} color={color.text.onAccent} strokeWidth={2.5} />
                          ) : null}
                        </View>
                        <Text style={[ty.caption, { color: color.text.muted }]}>{DAY_NAMES[i] ?? ""}</Text>
                      </View>
                    );
                  })}
                </View>
              </View>
            ) : null}

            {/* Weather row */}
            {data?.brief?.weather ? (
              <View
                style={{
                  flexDirection: "row",
                  alignItems: "center",
                  gap: space[3],
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  padding: space[3],
                }}
              >
                <CloudRain size={22} color={color.state.info} strokeWidth={1.75} />
                <View style={{ flex: 1 }}>
                  <Text style={ty.bodyMedium}>{data.brief.weather}</Text>
                  {data.brief.weather_sub && <Text style={ty.muted}>{data.brief.weather_sub}</Text>}
                </View>
              </View>
            ) : null}

            {/* Morning brief */}
            <View
              style={{
                backgroundColor: color.surface.card,
                borderRadius: radius.card,
                borderWidth: 1,
                borderColor: color.border.subtle,
                padding: space[4],
                gap: space[2],
              }}
            >
              <Text style={ty.caption} accessibilityRole="header">MORNING BRIEF</Text>
              {data?.brief?.text ? (
                <Text style={ty.body}>{data.brief.text}</Text>
              ) : (
                <View style={{ gap: space[2] }}>
                  <Text style={ty.muted}>No brief prepared for this morning yet.</Text>
                  <Button title="Brief me" tone="secondary" onPress={() => void makeBrief()} />
                </View>
              )}
            </View>

            {/* Coming up */}
            {data?.reminders && data.reminders.length > 0 && (
              <View
                style={{
                  backgroundColor: color.surface.card,
                  borderRadius: radius.card,
                  borderWidth: 1,
                  borderColor: color.border.subtle,
                  padding: space[4],
                  gap: space[3],
                }}
              >
                <Text style={ty.caption} accessibilityRole="header">COMING UP</Text>
                {data.reminders.map((rem, idx) => {
                  const label = typeof rem === "string" ? rem : (rem.title ?? rem.text ?? "");
                  return (
                    <View key={idx} style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                      <Bell size={18} color={color.accent.text} strokeWidth={1.75} />
                      <Text style={[ty.body, { flex: 1 }]}>{label}</Text>
                    </View>
                  );
                })}
              </View>
            )}

            {/* Office or home tomorrow? */}
            <View
              style={{
                backgroundColor: color.surface.card,
                borderRadius: radius.card,
                borderWidth: 1,
                borderColor: color.accent.primary,
                padding: space[4],
                gap: space[3],
              }}
            >
              <Text style={ty.h3}>Office or home tomorrow?</Text>
              <View
                style={{
                  flexDirection: "row",
                  backgroundColor: color.bg.raised,
                  borderRadius: radius.button,
                  padding: 3,
                  gap: 4,
                }}
              >
                {(["office", "home", "off"] as const).map((choice) => {
                  const label = choice === "office" ? "Office" : choice === "home" ? "Home" : "Off";
                  const selected = tomorrowChoice === choice;
                  return (
                    <Pressable
                      key={choice}
                      accessibilityRole="button"
                      accessibilityLabel={`Tomorrow: ${label}`}
                      accessibilityState={{ selected }}
                      onPress={() => void setTomorrow(choice)}
                      style={{
                        flex: 1,
                        minHeight: 40,
                        alignItems: "center",
                        justifyContent: "center",
                        borderRadius: radius.sm,
                        backgroundColor: selected ? color.accent.primary : "transparent",
                      }}
                    >
                      <Text
                        style={[
                          ty.small,
                          { color: selected ? color.text.onAccent : color.text.secondary, fontFamily: family.bodyMedium },
                        ]}
                      >
                        {label}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            </View>
          </>
        )}
      </ScrollView>
    </Screen>
  );
}

import { useFocusEffect } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";
import { type components, dublinDay, dublinHour, dublinToday, legLine, weatherLines } from "@yeti/api-client";
import {
  Bell,
  Bus,
  Check,
  CloudRain,
} from "lucide-react-native";

import { useLive } from "../../src/live";
import { OutfitView } from "../../src/OutfitView";
import { useSession } from "../../src/session";
import { color, family, radius, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

type TodayData = components["schemas"]["TodayOut"];
type Plan = components["schemas"]["OfficeDayIn"];

export default function Today() {
  const { api } = useSession();
  const { on } = useLive();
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

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again
  // A leave-by or running-late notice means the cards have changed.
  useEffect(() => on((e) => void ((e.type === "routine.notice" || e.type === "answered" || e.type === "ready") && load())), [on, load]);

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const makeBrief = async () => {
    setLoading(true);
    try {
      const res = await api.POST("/v1/today/brief");
      if (res.data) setData(res.data);
      else setNote("Could not make brief.");
    } catch {
      setNote("Could not make brief.");
    } finally {
      setLoading(false);
    }
  };

  const put = async (add: number, body: Plan, fail: string) => {
    try {
      const { response } = await api.PUT("/v1/office-days/{day}", { params: { path: { day: dublinDay(add) } }, body });
      if (!response.ok) return setNote(fail);
      await load();
      return true;
    } catch {
      setNote(fail);
    }
  };
  const setTomorrow = async (choice: "office" | "home" | "off") => {
    if (await put(1, { planned: choice }, "Could not save tomorrow's plan.")) setTomorrowChoice(choice);
  };

  const hours = dublinHour();
  const greeting = hours < 12 ? "Good morning" : hours < 18 ? "Good afternoon" : "Good evening";
  const dateFormatted = dublinToday();

  const today = dublinDay();
  const isOfficeDay = data?.office_week.days.some((d) => d.day === today && (d.actual === "office" || d.planned === "office"));
  const brief = data?.brief;
  const legs = brief?.legs ?? [];
  const weather = brief?.weather ? weatherLines(brief.weather) : null;
  const late = brief?.running_late;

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
            {late && (
              <View style={{ backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.state.warning, padding: space[4], gap: space[3] }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                  <View style={{ width: 14, height: 14, borderRadius: radius.full, backgroundColor: color.state.warning }} />
                  <View style={{ flex: 1 }}>
                    <Text style={[ty.h3, { color: color.text.primary }]} accessibilityRole="header">You’re running late</Text>
                    <Text style={ty.small}>{late.text}</Text>
                  </View>
                </View>
                {late.next && <Text style={ty.bodyMedium}>Next bus that works: {legLine(late.next)}</Text>}
                <Text style={ty.bodyMedium}>You’d arrive {late.arrive}</Text>
                {brief?.fake && <Text style={ty.caption}>(demo data)</Text>}
                <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
                  {late.choices.map((c) => (
                    <Button key={c.value} title={c.label} tone="secondary" onPress={() => void put(0, { planned: c.value }, "Could not save today's plan.")} />
                  ))}
                </View>
              </View>
            )}

            {data?.leave_by ? (
              <View style={{ backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, padding: space[4], gap: space[2] }}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                  <Bus size={22} color={color.accent.text} strokeWidth={1.75} />
                  <Text style={ty.muted}>Leave by</Text>
                  <Text style={[ty.display, { color: color.accent.text }]}>{data.leave_by}</Text>
                  <View style={{ flex: 1 }} />
                  {legs.length > 0 && legs.every((l) => l.live) && (
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: space[2], paddingVertical: 3, borderRadius: radius.full, backgroundColor: color.state.successSubtle }}>
                      <Check size={12} color={color.state.success} strokeWidth={2.5} />
                      <Text style={[ty.caption, { color: color.state.success }]}>Live</Text>
                    </View>
                  )}
                </View>
                {legs.map((l) => (
                  <Text key={l.mode} style={[ty.code, { color: color.text.secondary }]}>{legLine(l)}</Text>
                ))}
                {brief?.fake && <Text style={ty.caption}>(demo data)</Text>}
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
                    Office week · {data.office_week.done} of {data.office_week.target}
                  </Text>
                  <Pressable accessibilityRole="button" accessibilityLabel="Mark today a day off" hitSlop={12} onPress={() => void put(0, { planned: "off", actual: "off" }, "Could not mark day off.")}>
                    <Text style={[ty.small, { color: color.accent.text }]}>Mark today off</Text>
                  </Pressable>
                </View>
                <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
                  {data.office_week.days.map((d) => {
                    const isDone = d.actual === "office";
                    const isToday = d.day === today;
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
                        <Text style={[ty.caption, { color: color.text.muted }]}>{new Date(`${d.day}T00:00`).toLocaleDateString("en-IE", { weekday: "short" }).slice(0, 3)}</Text>
                      </View>
                    );
                  })}
                </View>
              </View>
            ) : null}

            {weather && (
              <View style={{ flexDirection: "row", alignItems: "center", gap: space[3], backgroundColor: color.surface.card, borderRadius: radius.card, padding: space[3] }}>
                <CloudRain size={22} color={color.state.info} strokeWidth={1.75} />
                <View style={{ flex: 1 }}>
                  <Text style={ty.bodyMedium}>{weather.now}</Text>
                  <Text style={ty.muted}>{weather.day}</Text>
                </View>
              </View>
            )}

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
            {data ? <Text style={ty.muted}>{`Shopping list: ${data.shopping_open} open`}</Text> : null}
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
                  return (
                    <View key={idx} style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
                      <Bell size={18} color={color.accent.text} strokeWidth={1.75} />
                      <Text style={[ty.body, { flex: 1 }]}>{rem}</Text>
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

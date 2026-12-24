import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Switch,
  Text,
  View,
} from "react-native";
import {
  Fan,
  Lightbulb,
  Lock,
  Play,
  Power,
  RotateCw,
  Sliders,
  Unlock,
} from "lucide-react-native";

import type { components } from "@yeti/api-client";

import { RoomAccess } from "../../src/RoomAccess";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Room = components["schemas"]["RoomOut"];

export default function Home() {
  const { api, me } = useSession();
  const router = useRouter();
  const [rooms, setRooms] = useState<Room[]>([]);
  const [myId, setMyId] = useState<string | null>(null);
  const [people, setPeople] = useState<components["schemas"]["PersonName"][]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.GET("/v1/home/rooms");
      if (res.data) {
        setRooms(res.data);
      }
      // names for "Private to …" and for who is in a room; a guest is refused and has no rooms
      const who = await api.GET("/v1/home/people");
      if (who.data) setPeople(who.data);
      const mine = await api.GET("/v1/me");
      if (mine.data) setMyId(mine.data.id);
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [api]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again

  const onRefresh = () => {
    setRefreshing(true);
    void load();
  };

  const handleAction = async (action: string, name: string) => {
    try {
      const res = await api.POST("/v1/home/actions", {
        body: { action, name },
      });
      if (!res.response.ok) {
        const detail = (res.error as { detail?: unknown } | undefined)?.detail;
        setNote(typeof detail === "string" ? detail : "That didn't work.");
      } else if (res.data?.waiting_approval) {
        setNote("Action sent. Waiting for owner's approval.");
      } else {
        void load();
      }
    } catch {
      setNote("Could not perform action.");
    }
  };

  const isGuest = me?.role === "guest";

  if (isGuest) {
    return (
      <Screen>
        <View style={{ padding: space[5], gap: space[3], alignItems: "center" }}>
          <Text style={ty.h2}>Guest access</Text>
          <Text style={ty.muted}>Guests do not have direct home controls.</Text>
        </View>
      </Screen>
    );
  }

  return (
    <Screen>
      <ScrollView
        contentContainerStyle={{ padding: space[5], gap: space[4] }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={color.accent.primary} />}
      >
        <View style={{ flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between", paddingTop: space[2] }}>
          <View style={{ flex: 1, gap: space[1] }}>
            <Text style={ty.h1} accessibilityRole="header">Home</Text>
            <Text style={ty.muted}>Through Home Assistant</Text>
          </View>
          <Button title="Routines" tone="secondary" style={{ minHeight: 40, paddingHorizontal: space[4] }} onPress={() => router.push("/routines")} />
          <IconButton
            icon={RotateCw}
            label="Refresh"
            tint={color.accent.text}
            onPress={() => void load()}
          />
        </View>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {loading && rooms.length === 0 ? (
          <View style={{ paddingVertical: space[8], alignItems: "center", gap: space[3] }}>
            <ActivityIndicator size="large" color={color.accent.primary} />
            <Text style={ty.muted}>Loading rooms...</Text>
          </View>
        ) : rooms.length === 0 ? (
          <View style={{ paddingVertical: space[6], alignItems: "center" }}>
            <Text style={ty.muted}>No rooms available.</Text>
          </View>
        ) : (
          rooms
            .map((room) => {
            return (
              <View key={room.id} style={{ gap: space[2] }}>
                <Text style={ty.caption} accessibilityRole="header">
                  {room.name.toUpperCase()}
                </Text>
                <RoomAccess room={room} people={people} myId={myId} onChanged={() => { setNote(null); void load(); }} onFailed={() => setNote("That change didn’t save.")} />

                <View style={{ gap: space[2] }}>
                  {room.devices.map((device) => {
                    const domain = device.domain;
                    const isLight = domain === "light";
                    const isSwitch = domain === "switch";
                    const isScene = domain === "scene";
                    const isLock = domain === "lock";
                    const isFan = domain === "fan";
                    const isOn = device.state.toLowerCase() === "on";
                    const isLocked = device.state.toLowerCase() === "locked";

                    if (isLight || isSwitch || isFan) {
                      return (
                        <View
                          key={device.name}
                          style={{
                            flexDirection: "row",
                            alignItems: "center",
                            gap: space[3],
                            backgroundColor: color.surface.card,
                            borderRadius: radius.card,
                            padding: space[3],
                          }}
                        >
                          {isLight ? (
                            <Lightbulb size={22} color={isOn ? color.accent.text : color.text.muted} strokeWidth={1.75} />
                          ) : isFan ? (
                            <Fan size={22} color={isOn ? color.accent.text : color.text.muted} strokeWidth={1.75} />
                          ) : (
                            <Power size={22} color={isOn ? color.accent.text : color.text.muted} strokeWidth={1.75} />
                          )}
                          <Pressable
                            accessibilityRole={isLight ? "button" : undefined}
                            accessibilityLabel={isLight ? `Adjust ${device.name}` : undefined}
                            disabled={!isLight}
                            onPress={() => router.push({ pathname: "/light", params: { name: device.name } })}
                            style={{ flex: 1, minHeight: 44, justifyContent: "center" }}
                          >
                            <Text style={ty.bodyMedium}>{device.name}</Text>
                            <Text style={ty.muted}>{!isOn ? "Off" : device.brightness != null ? `On · ${device.brightness}%` : "On"}</Text>
                          </Pressable>
                          <Switch
                            accessibilityLabel={device.name}
                            value={isOn}
                            onValueChange={(val) => {
                              const action = val ? "turn_on" : "turn_off";
                              void handleAction(action, device.name);
                            }}
                            trackColor={{ false: color.bg.raised, true: color.accent.primary }}
                            thumbColor={isOn ? color.text.onAccent : color.text.muted}
                          />
                        </View>
                      );
                    }

                    if (isScene) {
                      return (
                        <View
                          key={device.name}
                          style={{
                            flexDirection: "row",
                            alignItems: "center",
                            gap: space[3],
                            backgroundColor: color.surface.card,
                            borderRadius: radius.card,
                            padding: space[3],
                          }}
                        >
                          <Play size={22} color={color.text.muted} strokeWidth={1.75} />
                          <View style={{ flex: 1 }}>
                            <Text style={ty.bodyMedium}>{device.name}</Text>
                            <Text style={ty.muted}>Scene</Text>
                          </View>
                          <Button
                            title="Run"
                            tone="secondary"
                            style={{ minHeight: 40, paddingHorizontal: space[4] }}
                            onPress={() => void handleAction("turn_on", device.name)}
                          />
                        </View>
                      );
                    }

                    if (isLock) {
                      return (
                        <View
                          key={device.name}
                          style={{
                            flexDirection: "row",
                            alignItems: "center",
                            gap: space[3],
                            backgroundColor: color.surface.card,
                            borderRadius: radius.card,
                            padding: space[3],
                          }}
                        >
                          {isLocked ? (
                            <Lock size={22} color={color.state.warning} strokeWidth={1.75} />
                          ) : (
                            <Unlock size={22} color={color.state.warning} strokeWidth={1.75} />
                          )}
                          <View style={{ flex: 1 }}>
                            <Text style={ty.bodyMedium}>{device.name}</Text>
                            <Text style={ty.muted}>
                              {isLocked ? "Locked" : "Unlocked · locking asks for approval"}
                            </Text>
                          </View>
                          <Button
                            title={isLocked ? "Unlock" : "Lock"}
                            tone="secondary"
                            style={{ minHeight: 40, paddingHorizontal: space[4] }}
                            onPress={() => {
                              const action = isLocked ? "unlock" : "lock";
                              void handleAction(action, device.name);
                            }}
                          />
                        </View>
                      );
                    }

                    return (
                      <View
                        key={device.name}
                        style={{
                          flexDirection: "row",
                          alignItems: "center",
                          gap: space[3],
                          backgroundColor: color.surface.card,
                          borderRadius: radius.card,
                          padding: space[3],
                        }}
                      >
                        <Power size={22} color={color.text.muted} strokeWidth={1.75} />
                        <View style={{ flex: 1 }}>
                          <Text style={ty.bodyMedium}>{device.name}</Text>
                          <Text style={ty.muted}>{device.state}</Text>
                        </View>
                      </View>
                    );
                  })}
                </View>
              </View>
            );
          })
        )}
      </ScrollView>
    </Screen>
  );
}

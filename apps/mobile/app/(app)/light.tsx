import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { useCallback, useState } from "react";
import { Pressable, ScrollView, Switch, Text, View } from "react-native";
import Svg, { Circle, Defs, RadialGradient, Stop } from "react-native-svg";
import type { components } from "@yeti/api-client";
import { light } from "@yeti/design-tokens";

import { useSession } from "../../src/session";
import { Slider } from "../../src/Slider";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Device = components["schemas"]["DeviceOut"];
type Room = components["schemas"]["RoomOut"];
type Change = { brightness?: number; color?: string; temperature?: number };

// Home Assistant reports no colour, so only what was picked on this screen is marked and drawn.
export default function Light() {
  const { api } = useSession();
  const router = useRouter();
  const { name } = useLocalSearchParams<{ name: string }>();
  const [found, setFound] = useState<{ d: Device; room: Room } | null | undefined>(undefined);
  const [mode, setMode] = useState<"Colour" | "White">("Colour");
  const [level, setLevel] = useState(100);
  const [temp, setTemp] = useState(2700);
  const [picked, setPicked] = useState<(typeof light.swatches)[number] | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api.GET("/v1/home/rooms");
      const all = (data ?? []).flatMap((room) => room.devices.map((d) => ({ d, room })));
      const mine = all.find((x) => x.d.name === name && x.d.domain === "light") ?? null;
      setFound(mine);
      if (mine?.d.brightness != null) setLevel(mine.d.brightness);
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    }
  }, [api, name]);

  useFocusEffect(useCallback(() => void load(), [load])); // a hidden tab stays mounted: read again

  async function act(action: string, change?: Change) {
    setNote(null);
    try {
      const { error, response } = await api.POST("/v1/home/actions", { body: { action, name, ...change } });
      const detail = (error as { detail?: unknown } | undefined)?.detail;
      if (!response.ok) setNote(typeof detail === "string" ? detail : "That didn't work.");
      await load();
    } catch {
      setNote("Could not reach the server.");
    }
  }
  const set = (change: Change) => void act("light_set", change);

  const on = found?.d.state === "on";
  const glow = mode === "Colour" ? (picked?.hex ?? light.whites.warm) : temp < 3500 ? light.whites.warm : temp < 5000 ? light.whites.mid : light.whites.cool;

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Home" onPress={() => router.navigate("/home")} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          {name}
        </Text>
      </View>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }}>
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
        {found === null && <Text style={ty.muted}>You can't control that light.</Text>}
        {found && (
          <>
            <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
              <View style={{ flex: 1, gap: space[1] }}>
                <Text style={ty.muted}>{found.room.name} · through Home Assistant</Text>
                {found.room.private_to && <Text style={[ty.caption, { color: color.state.private }]}>Private room</Text>}
              </View>
              <Switch
                accessibilityLabel="Power"
                value={on}
                onValueChange={(v) => void act(v ? "turn_on" : "turn_off")}
                trackColor={{ false: color.bg.raised, true: color.accent.primary }}
                thumbColor={on ? color.text.onAccent : color.text.muted}
              />
            </View>
            <View style={{ alignItems: "center" }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
              <Svg width={160} height={160} opacity={on ? 0.25 + (level / 100) * 0.75 : 0.1}>
                <Defs>
                  <RadialGradient id="glow" cx="50%" cy="50%" r="50%">
                    <Stop offset="0" stopColor={glow} stopOpacity="1" />
                    <Stop offset="1" stopColor={glow} stopOpacity="0" />
                  </RadialGradient>
                </Defs>
                <Circle cx="80" cy="80" r="80" fill="url(#glow)" />
              </Svg>
            </View>
            <Text style={ty.muted}>Brightness · {level}%</Text>
            <Slider label="Brightness" value={level} min={1} max={100} step={1} nudge={10} unit="%" onChange={setLevel} onDone={(n) => set({ brightness: n })} />
            <View style={{ flexDirection: "row", backgroundColor: color.bg.raised, borderRadius: radius.button, padding: space[1] }}>
              {(["Colour", "White"] as const).map((m) => (
                <Pressable key={m} accessibilityRole="button" accessibilityLabel={m} accessibilityState={{ selected: mode === m }} onPress={() => setMode(m)} style={{ flex: 1, minHeight: 44, alignItems: "center", justifyContent: "center", borderRadius: radius.sm, backgroundColor: mode === m ? color.surface.elevated : "transparent" }}>
                  <Text style={[ty.bodyMedium, { color: mode === m ? color.text.primary : color.text.muted }]}>{m}</Text>
                </Pressable>
              ))}
            </View>
            {mode === "Colour" ? (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[3] }}>
                {light.swatches.map((s) => (
                  <Pressable
                    key={s.css}
                    accessibilityRole="button"
                    accessibilityLabel={s.name}
                    accessibilityState={{ selected: picked?.css === s.css }}
                    onPress={() => {
                      setPicked(s);
                      set({ color: s.css });
                    }}
                    style={{ width: 44, height: 44, borderRadius: radius.full, backgroundColor: s.hex, borderWidth: 3, borderColor: picked?.css === s.css ? color.text.primary : color.bg.base }}
                  />
                ))}
              </View>
            ) : (
              <>
                <Text style={ty.muted}>Warm to cool · {temp} K</Text>
                <Slider label="Warm to cool" value={temp} min={2500} max={6500} step={100} nudge={100} unit=" K" gradient={[light.whites.warm, light.whites.mid, light.whites.cool]} onChange={setTemp} onDone={(n) => set({ temperature: n })} />
              </>
            )}
            <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
              {light.presets.map((p) => (
                <Pressable
                  key={p.name}
                  accessibilityRole="button"
                  accessibilityLabel={p.name}
                  onPress={() => {
                    setTemp(p.temperature);
                    setLevel(p.brightness);
                    setPicked(null);
                    set({ temperature: p.temperature, brightness: p.brightness });
                  }}
                  style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[4], borderRadius: radius.full, backgroundColor: color.surface.elevated }}
                >
                  <Text style={ty.small}>{p.name}</Text>
                </Pressable>
              ))}
            </View>
            <Button title="Make a routine with this light" tone="secondary" onPress={() => router.push({ pathname: "/routine", params: { device: name, level: String(level), t: String(Date.now()) } })} />
          </>
        )}
      </ScrollView>
    </Screen>
  );
}

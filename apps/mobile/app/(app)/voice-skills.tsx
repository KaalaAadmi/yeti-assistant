import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import {
  ScrollView,
  Switch,
  Text,
  View,
} from "react-native";
import { ChevronLeft, Mic, Moon, Sparkles, Volume2 } from "lucide-react-native";

import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen, Section } from "../../src/ui";

type Skill = {
  id: string;
  name: string;
  enabled: boolean;
  description?: string;
};

type Routine = {
  name: string;
  enabled: boolean;
  config?: Record<string, unknown>;
};

export default function VoiceSkills() {
  const { api } = useSession();
  const router = useRouter();
  const [routines, setRoutines] = useState<Routine[]>([]);
  const [note, setNote] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const routinesRes = await api.GET("/v1/routines");
      if (routinesRes && routinesRes.data) {
        setRoutines(routinesRes.data as unknown as Routine[]);
      }
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  const toggleRoutine = async (name: string, enabled: boolean) => {
    try {
      await api.PATCH("/v1/routines/{name}", {
        params: { path: { name } },
        body: { enabled },
      });
      setRoutines((prev) => prev.map((r) => (r.name === name ? { ...r, enabled } : r)));
    } catch {
      setNote("Could not update skill.");
    }
  };

  const morningRoutine = routines.find((r) => r.name === "morning");

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2], paddingTop: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to Settings" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">
          Voice and skills
        </Text>
      </View>

      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[4] }}>
        <Text style={ty.h1} accessibilityRole="header">Voice and skills</Text>

        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}

        {/* Voice */}
        <Section title="Voice">
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
            <Mic size={22} color={color.accent.text} strokeWidth={1.75} />
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={ty.bodyMedium}>YETI knows your voice</Text>
              <Text style={ty.caption}>Enrolled voiceprint</Text>
            </View>
          </View>
        </Section>

        {/* Routines & Skills */}
        <Section title="Routines">
          <View style={{ flexDirection: "row", alignItems: "center", gap: space[3] }}>
            <Sparkles size={22} color={color.accent.text} strokeWidth={1.75} />
            <View style={{ flex: 1, gap: 2 }}>
              <Text style={ty.bodyMedium}>Morning brief</Text>
              <Text style={ty.caption}>Weather, commute, reminders</Text>
            </View>
            <Switch
              accessibilityLabel="Morning brief"
              value={morningRoutine?.enabled ?? true}
              onValueChange={(val) => void toggleRoutine("morning", val)}
              trackColor={{ false: color.bg.raised, true: color.accent.primary }}
              thumbColor={morningRoutine?.enabled ?? true ? color.text.onAccent : color.text.muted}
            />
          </View>
          {routines
            .filter((r) => r.name !== "morning")
            .map((r) => (
              <View key={r.name} style={{ flexDirection: "row", alignItems: "center", gap: space[3], marginTop: space[2] }}>
                <Sparkles size={22} color={color.accent.text} strokeWidth={1.75} />
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={ty.bodyMedium}>{r.name.replace(/_/g, " ")}</Text>
                </View>
                <Switch
                  accessibilityLabel={`Toggle ${r.name}`}
                  value={r.enabled}
                  onValueChange={(val) => void toggleRoutine(r.name, val)}
                  trackColor={{ false: color.bg.raised, true: color.accent.primary }}
                  thumbColor={r.enabled ? color.text.onAccent : color.text.muted}
                />
              </View>
            ))}
        </Section>

        <Text style={[ty.caption, { color: color.text.muted }]}>
          Skills YETI writes itself arrive in Proposals first.
        </Text>
      </ScrollView>
    </Screen>
  );
}

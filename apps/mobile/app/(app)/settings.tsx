import { useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { useEffect, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { isRegistered } from "../../src/approvals";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, IconButton, Screen } from "../../src/ui";

type Style = "composed" | "tired";
const BLURB: Record<Style, { text: string; example: string }> = {
  composed: { text: "A calm, precise, quietly witty butler who sees what you'll need next.", example: "The living room lights are off, sir. The kettle, I assume, is next." },
  tired: { text: "The original weary deadpan.", example: "Lights off, sir. Like my enthusiasm." },
};

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <View style={{ gap: space[2] }}>
      <Text style={ty.caption} accessibilityRole="header">{title.toUpperCase()}</Text>
      <View style={{ backgroundColor: color.surface.card, borderRadius: radius.card, borderWidth: 1, borderColor: color.border.subtle, padding: space[4], gap: space[3] }}>{children}</View>
    </View>
  );
}

export default function Settings() {
  const { api, me, signOut } = useSession();
  const router = useRouter();
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [style, setStyle] = useState<Style>("composed");
  const [linked, setLinked] = useState(false);
  const [registered, setRegistered] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    void api.GET("/v1/me").then(({ data }) => {
      if (!data) return setNote("Something went wrong on the server. Please try again.");
      setName(data.display_name);
      setAddress(data.address ?? "");
      setStyle(data.personality);
      setLinked(data.discord_linked);
    }, () => setNote("I can't reach YETI right now. Is core running?"));
    void isRegistered().then(setRegistered);
  }, [api]);

  async function save() {
    const { data } = await api.PATCH("/v1/me/settings", { body: { personality: style, address } });
    setNote(data ? "Saved." : "That form of address isn't allowed. Use letters, spaces, ' - or . only, up to 30.");
  }

  async function unlink() {
    const { response } = await api.DELETE("/v1/me/discord");
    if (response.ok) {
      setLinked(false);
      setNote("Unlinked. Discord treats you as a guest until you link again with /link.");
    } else setNote("That didn't work. Please try again.");
  }

  return (
    <Screen>
      <View style={{ flexDirection: "row", alignItems: "center", paddingHorizontal: space[2] }}>
        <IconButton icon={ChevronLeft} label="Back to More" onPress={() => router.back()} />
        <Text style={[ty.h3, { flex: 1, textAlign: "center", marginRight: 44 }]} accessibilityRole="header">Settings</Text>
      </View>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[5] }} keyboardShouldPersistTaps="handled">
        {note && <Text accessibilityRole="alert" style={ty.small}>{note}</Text>}
        <Section title="You">
          <Text style={ty.muted}>Name</Text>
          <Text style={ty.body}>{name}</Text>
          <Text style={ty.muted}>YETI calls you</Text>
          <TextInput
            accessibilityLabel="YETI calls you"
            value={address}
            onChangeText={setAddress}
            maxLength={30}
            placeholder="your first name"
            placeholderTextColor={color.text.muted}
            style={[ty.body, { minHeight: 44, borderBottomWidth: 1, borderBottomColor: color.border.strong }]}
          />
        </Section>
        <Section title="Personality">
          <View style={{ flexDirection: "row", backgroundColor: color.bg.raised, borderRadius: radius.button, padding: 3 }}>
            {(["composed", "tired"] as const).map((s) => (
              <Pressable
                key={s}
                accessibilityRole="button"
                accessibilityState={{ selected: style === s }}
                accessibilityLabel={s === "composed" ? "Composed" : "Tired"}
                onPress={() => setStyle(s)}
                style={{ flex: 1, minHeight: 40, alignItems: "center", justifyContent: "center", borderRadius: radius.sm, backgroundColor: style === s ? color.surface.elevated : "transparent" }}
              >
                <Text style={[ty.small, { color: style === s ? color.text.primary : color.text.muted }]}>{s === "composed" ? "Composed" : "Tired"}</Text>
              </Pressable>
            ))}
          </View>
          <Text style={ty.small}>{BLURB[style].text}</Text>
          <Text style={[ty.muted, { fontStyle: "italic" }]}>“{BLURB[style].example}”</Text>
          <Button title="Save" onPress={() => void save()} />
        </Section>
        <Section title="This iPhone">
          <Text style={ty.body}>Approvals with Face ID</Text>
          <Text style={ty.muted}>{registered ? "Registered on this iPhone." : "Not registered yet."}</Text>
          <Button title={registered ? "Register this iPhone again" : "Register this iPhone"} tone="secondary" onPress={() => router.push("/register")} />
        </Section>
        <Section title="Accounts">
          <Text style={ty.body}>Discord</Text>
          <Text style={ty.muted}>{linked ? "Linked." : "Not linked. Type /link in the house server."}</Text>
          {linked && <Button title="Unlink Discord" tone="danger" onPress={() => void unlink()} />}
        </Section>
        <Button
          title={`Sign out ${me?.name.split(" ")[0] ?? ""}`.trim()}
          tone="danger"
          onPress={async () => {
            await signOut();
            router.replace("/sign-in");
          }}
        />
      </ScrollView>
    </Screen>
  );
}

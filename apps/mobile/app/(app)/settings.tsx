import { dublinDay, isLastMethod, LAST_METHOD } from "@yeti/api-client";
import { useFocusEffect, useRouter } from "expo-router";
import { ChevronLeft } from "lucide-react-native";
import { useCallback, useState } from "react";
import { Pressable, ScrollView, Text, TextInput, View } from "react-native";

import { thisDeviceId } from "../../src/approvals";
import { notificationsAllowed } from "../../src/push";
import { refused } from "../../src/refused";
import { OnlyYours } from "../../src/Away";
import { useSession } from "../../src/session";
import { color, family, radius, space, ty } from "../../src/theme";
import { Calendars, LocationSharing, Mornings, TapToTalk } from "../../src/personalSettings";
import { Button, IconButton, Screen, Section } from "../../src/ui";
import type { components } from "@yeti/api-client";

type Style = "composed" | "tired";
const BLURB: Record<Style, { text: string; example: string }> = {
  composed: { text: "A calm, precise, quietly witty butler who sees what you'll need next.", example: "The living room lights are off, sir. The kettle, I assume, is next." },
  tired: { text: "The original weary deadpan.", example: "Lights off, sir. Like my enthusiasm." },
};

const KIND_NAME: Record<string, string> = { reminder: "Reminders", brief: "Morning brief", night_before: "Office or home tomorrow", running_late: "Running late" };

type DeviceItem = components["schemas"]["PhoneOut"];
const PHONE_STATUS: Record<string, string> = { active: "Active", pending: "Waiting for approval from your web app" };
const phoneStatus = (d: DeviceItem) => PHONE_STATUS[d.status ?? "active"] ?? d.status;
/** A waiting phone's approval card ends with the same code (core: `code_of`). Only from the id this
 * phone kept: core's list holds whatever key is waiting now, swapped in or not. */
const thisPhoneStatus = (d: DeviceItem, kept: string) =>
  d.status === "pending" ? `${phoneStatus(d)} · code ${kept.slice(0, 4).toUpperCase()}` : phoneStatus(d);
type NoticeSetting = components["schemas"]["NoticeSettingOut"];
type Passkey = components["schemas"]["PasskeyRow"];

export default function Settings() {
  const { api, me, signOut, fresh } = useSession();
  const router = useRouter();
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [style, setStyle] = useState<Style>("composed");
  const [linked, setLinked] = useState(false);
  const [deviceId, setDeviceId] = useState<string | null>(null);
  const [noticesOn, setNoticesOn] = useState(true);
  const [devices, setDevices] = useState<DeviceItem[]>([]);
  const mine = devices.some((d) => d.id === deviceId);
  const [noticeSettings, setNoticeSettings] = useState<NoticeSetting[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [passkeys, setPasskeys] = useState<Passkey[]>([]);
  const [lastOne, setLastOne] = useState<string | null>(null); // asked once already to remove it
  const say = useCallback((text: string) => setNote(text), []);

  const loadMine = useCallback(() => {
    void api.GET("/v1/me").then(({ data }) => {
      if (!data) return setNote("Something went wrong on the server. Please try again.");
      setName(data.display_name);
      setAddress(data.address ?? "");
      setStyle(data.personality);
      setLinked(data.discord_linked);
    }, () => setNote("I can't reach YETI right now. Is core running?"));
  }, [api]);
  const load = async () => {
    void thisDeviceId().then(setDeviceId);
    void notificationsAllowed().then(setNoticesOn).catch(() => {});
    void api.GET("/v1/devices").then(({ data }) => {
      if (data) setDevices(data);
    });
    void api.GET("/v1/passkeys").then(({ data }) => setPasskeys(data?.items ?? []));
    void api.GET("/v1/notices/settings").then(({ data }) => {
      if (data) setNoticeSettings(data);
    });
  };

  // a hidden tab stays mounted: read again each time it is opened
  useFocusEffect(loadMine); // not on a Tailscale flip: that would undo what is half typed
  useFocusEffect(
    useCallback(() => {
    void load();
  }, [api, me?.away]),
  );

  async function save() {
    const { data } = await api.PATCH("/v1/me/settings", { body: { personality: style, address } });
    setNote(data ? "Saved." : "That form of address isn't allowed. Use letters, spaces, ' - or . only, up to 30.");
  }

  async function removeDevice(id: string, web = false) {
    if (isLastMethod(id, devices, passkeys) && lastOne !== id) {
      setLastOne(id);
      return;
    }
    setLastOne(null);
    const params = { params: { path: { device_id: id } } };
    const res = await fresh(() => (web ? api.DELETE("/v1/passkeys/{device_id}", params) : api.DELETE("/v1/devices/{device_id}", params)));
    if (res.response.ok) {
      setNote("Device removed.");
      void load();
    } else {
      setNote("Could not remove device.");
    }
  }

  async function setChannel(kind: string, channel: "phone" | "discord" | "both") {
    const updated = noticeSettings.map((s) => (s.kind === kind ? { ...s, channel } : s));
    setNoticeSettings(updated);
    const problem = await refused(api.PATCH("/v1/notices/settings", { body: { settings: [{ kind, channel }] } }), "That didn't save. Please try again.");
    if (problem) {
      setNote(problem);
      void load(); // put the switch back to what core holds
    }
  }

  async function sendTestNotice() {
    const res = await api.POST("/v1/notices/test", { params: { query: { kind: "reminder" } } });
    if (res.response.ok) {
      setNote("Test notice sent. It shows when the app is closed.");
    } else {
      setNote("Failed to send test notice.");
    }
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
        <Mornings api={api} say={say} />
        <Calendars api={api} say={say} />
        <LocationSharing api={api} say={say} />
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
        <TapToTalk />
        <Section title="This iPhone & Devices">
          <Text style={ty.body}>Approvals with Face ID</Text>
          <Text style={ty.muted}>{mine ? thisPhoneStatus(devices.find((d) => d.id === deviceId)!, deviceId!) : "Not registered"}</Text>
          <Button title={mine ? "Register this iPhone again" : "Register this iPhone"} tone="secondary" onPress={() => router.push("/register")} />
          {devices.length > 0 && (
            <View style={{ gap: space[2], marginTop: space[2] }}>
              <Text style={ty.caption}>REGISTERED PHONES</Text>
              <OnlyYours />
              {devices.map((d) => (
                <View key={d.id} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingVertical: space[1] }}>
                  <View style={{ flex: 1 }}>
                    <Text style={ty.body}>{d.platform.toUpperCase()} · {d.yours ? "Your phone" : d.person}</Text>
                    <Text style={ty.muted}>{phoneStatus(d)}</Text>
                  </View>
                  <Button title={lastOne === d.id ? "Remove anyway" : "Remove"} tone="danger" onPress={() => void removeDevice(d.id)} />
                </View>
              ))}
            </View>
          )}
          {passkeys.length > 0 && (
            <View style={{ gap: space[2], marginTop: space[2] }}>
              <Text style={ty.caption}>BROWSER PASSKEYS</Text>
              {passkeys.map((k) => (
                <View key={k.id} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingVertical: space[1] }}>
                  <View style={{ flex: 1 }}>
                    <Text style={ty.body}>Browser · added {dublinDay(0, new Date(k.created_at))}</Text>
                    <Text style={ty.muted}>{k.status === "pending" ? "Waiting for approval" : "Active"}</Text>
                  </View>
                  <Button title={lastOne === k.id ? "Remove anyway" : "Remove passkey"} tone="danger" onPress={() => void removeDevice(k.id, true)} />
                </View>
              ))}
            </View>
          )}
          {lastOne && <Text accessibilityRole="alert" style={[ty.small, { color: color.state.danger }]}>{LAST_METHOD}</Text>}
        </Section>
        <Section title="Notices">
          <Text style={ty.body}>Notification Channels</Text>
          <Text style={ty.muted}>Choose where YETI reaches you for each type of update.</Text>
          {!noticesOn && <Button title="Turn on notices on this iPhone" tone="secondary" onPress={() => router.push("/notify")} />}
          {noticeSettings.map((s) => (
            <View key={s.kind} style={{ gap: space[1], paddingVertical: space[1] }}>
              <Text style={[ty.body, { fontFamily: family.bodyMedium }]}>{(KIND_NAME[s.kind] ?? s.kind).toUpperCase()}</Text>
              <View style={{ flexDirection: "row", backgroundColor: color.bg.raised, borderRadius: radius.button, padding: 3 }}>
                {(["phone", "discord", "both"] as const).map((ch) => (
                  <Pressable
                    key={ch}
                    accessibilityRole="button"
                    accessibilityLabel={`${KIND_NAME[s.kind] ?? s.kind}: ${ch === "phone" ? "iPhone" : ch === "discord" ? "Discord" : "Both"}`}
                    accessibilityState={{ selected: s.channel === ch }}
                    onPress={() => void setChannel(s.kind, ch)}
                    style={{ flex: 1, minHeight: 36, alignItems: "center", justifyContent: "center", borderRadius: radius.sm, backgroundColor: s.channel === ch ? color.surface.elevated : "transparent" }}
                  >
                    <Text style={[ty.caption, { color: s.channel === ch ? color.text.primary : color.text.muted }]}>{ch === "phone" ? "iPhone" : ch === "discord" ? "Discord" : "Both"}</Text>
                  </Pressable>
                ))}
              </View>
            </View>
          ))}
          <Button title="Send test notice" tone="secondary" onPress={() => void sendTestNotice()} />
        </Section>
        <Section title="Accounts">
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Discord account"
            onPress={() => router.push("/discord-link" as never)}
            style={{ minHeight: 44, justifyContent: "center" }}
          >
            <Text style={ty.body}>Discord</Text>
            <Text style={ty.muted}>{linked ? "Linked" : "Not linked"}</Text>
          </Pressable>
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

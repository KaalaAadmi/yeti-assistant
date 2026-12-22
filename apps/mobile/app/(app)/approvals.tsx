import { clockTime } from "@yeti/api-client";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { LockKeyhole, ScanFace, ShieldCheck } from "lucide-react-native";
import { useCallback, useEffect, useState } from "react";
import { Modal, Pressable, ScrollView, Text, View } from "react-native";
import Animated from "react-native-reanimated";
import { overlay } from "@yeti/design-tokens";
import { SIGNED_BY_PHONE, detailsOf, deviceOf, verbOf } from "@yeti/api-client";

import { type Decision, type Kind, NotRegistered, decide, Settled, failureCode, isRegistered } from "../../src/approvals";
import { success, warning } from "../../src/haptics";
import { useLive } from "../../src/live";
import { fade, rise, sheetIn, useReduceMotion } from "../../src/motion";
import { Orb } from "../../src/Orb";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Button, Screen } from "../../src/ui";

type Item = {
  kind: Kind;
  id: string;
  title: string;
  meta: string;
  warning?: string;
  expires: Date;
  action?: {
    server?: string;
    tool?: string;
    input?: Record<string, unknown>;
    screenshot_url?: string;
  } | null;
};
type Outcome = { decision: Decision; line: string };

const minutesLeft = (d: Date) => Math.max(0, Math.round((d.getTime() - Date.now()) / 60000));
const formatCountdown = (d: Date, now: number) => {
  const total = Math.max(0, Math.floor((d.getTime() - now) / 1000));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${m}m ${s < 10 ? "0" : ""}${s}s`;
};

export default function Approvals() {
  const { api } = useSession();
  const { pulse } = useLive();
  const router = useRouter();
  const { open: openId } = useLocalSearchParams<{ open?: string }>();
  const reduce = useReduceMotion();
  const [items, setItems] = useState<Item[] | null>(null);
  const [registered, setRegistered] = useState(true);
  const [open, setOpen] = useState<Item | null>(null);
  const [scanning, setScanning] = useState(false);
  const [done, setDone] = useState<Outcome | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [details, setDetails] = useState(false);
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    // the list too: a card that runs out while the screen is open must stop offering Approve
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const load = useCallback(async () => {
    try {
      const [a, l] = await Promise.all([api.GET("/v1/approvals"), api.GET("/v1/discord/link-requests")]);
      if (!a.data) return setNote("Something went wrong on the server. Please try again.");
      setNote(null);
      const approvals: Item[] = a.data
        .filter((r) => r.status === "pending")
        .map((r) => ({
          kind: "approval",
          id: r.id,
          title: r.summary,
          meta: r.category,
          expires: new Date(r.expires_at),
          action: r.action as Item["action"],
        }));
      const links: Item[] = (l.data ?? []).map((r) => ({
        kind: "link",
        id: r.id,
        title: `Link Discord ${r.discord_name} to you?`,
        meta: "Asked with /link",
        warning: "Only approve if this is your own Discord account.",
        expires: new Date(r.expires_at),
      }));
      setItems([...links, ...approvals]);
    } catch {
      setNote("I can't reach YETI right now. Is core running?");
    }
    setRegistered(await isRegistered());
  }, [api]);

  // a tap on an approval notification: the notice id is the approval id
  useEffect(() => {
    const wanted = items?.find((i) => i.id === openId);
    if (wanted) setOpen(wanted);
  }, [items, openId]);

  useFocusEffect(useCallback(() => void load(), [load]));
  useEffect(() => void load(), [load, pulse]);

  async function choose(item: Item, decision: Decision) {
    setScanning(true);
    try {
      const result = await decide(api, item.kind, item.id, decision);
      setScanning(false);
      setOpen(null);
      if (decision === "approve") success();
      else warning();
      setDone({ decision, line: result || (decision === "approve" ? "Done." : "Nothing was changed.") });
      void load();
    } catch (e) {
      setScanning(false);
      const code = e instanceof NotRegistered ? "NotRegistered" : failureCode(e);
      if (code === "Cancelled") return; // the person backed out of Face ID: say nothing
      warning();
      setOpen(null);
      if (code === "NeedsRealDevice") {
        router.push("/register");
        return void load();
      }
      // Reload first: a successful load clears the note, which would erase this message.
      const why = e instanceof Settled ? e.message : code === "NotRegistered" || code === "KeyGone" ? "This iPhone's approval key isn't valid any more. Register it again." : "That didn't work. Please try again.";
      void load().then(() => setNote(why));
    }
  }

  if (done) {
    return (
      <Screen>
        <Animated.View entering={fade(reduce)} style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[4] }}>
          <Orb state={done.decision === "approve" ? "done" : "failed"} size={96} />
          <Text style={ty.h1} accessibilityRole="header">{done.decision === "approve" ? "Approved" : "Rejected"}</Text>
          <Text style={[ty.small, { textAlign: "center" }]}>{done.line}</Text>
          <Button title="Back to approvals" tone="secondary" onPress={() => setDone(null)} />
        </Animated.View>
      </Screen>
    );
  }

  const late = (i: Item) => i.expires.getTime() <= now;

  return (
    <Screen>
      <ScrollView contentContainerStyle={{ padding: space[5], gap: space[3] }}>
        <Text style={[ty.h1]} accessibilityRole="header">Approvals</Text>
        <Text style={ty.small}>Approve with Face ID on this iPhone.</Text>
        {note && <Text accessibilityRole="alert" style={[ty.small, { color: color.state.danger }]}>{note}</Text>}
        {!registered && (
          <Pressable accessibilityRole="button" accessibilityLabel="Register this iPhone for approvals" onPress={() => router.push("/register")} style={{ flexDirection: "row", gap: space[3], alignItems: "center", padding: space[4], borderRadius: radius.bubble, backgroundColor: color.accent.subtle }}>
            <ScanFace size={24} color={color.accent.text} strokeWidth={1.75} />
            <Text style={[ty.h3, { flex: 1 }]}>Register this iPhone to approve</Text>
          </Pressable>
        )}
        {items?.length === 0 && <Text style={ty.muted}>Nothing is waiting for you.</Text>}
        {(items ?? []).map((i) => (
          <Animated.View key={`${i.kind}-${i.id}`} entering={rise(reduce)}>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel={`${i.title}. ${late(i) ? "Expired." : `${minutesLeft(i.expires)} minutes left.`}`}
              onPress={() => { setDetails(false); setOpen(i); }}
              style={{ padding: space[4], gap: space[2], borderRadius: radius.bubble, borderWidth: 1, borderColor: color.state.warning, backgroundColor: color.surface.card }}
            >
              <View style={{ flexDirection: "row", gap: space[3], alignItems: "center" }}>
                {i.kind === "link" ? <ShieldCheck size={22} color={color.state.warning} strokeWidth={1.75} /> : <LockKeyhole size={22} color={color.state.warning} strokeWidth={1.75} />}
                <Text style={[ty.h3, { flex: 1 }]}>{i.title}</Text>
              </View>
              <Text style={ty.muted}>{i.meta} · {late(i) ? `Expired at ${clockTime(i.expires)}` : minutesLeft(i.expires) > 60 ? `Lapses ${clockTime(i.expires)}` : `${minutesLeft(i.expires)} min left`}</Text>
              {i.warning && (
                <View style={{ backgroundColor: color.state.warningSubtle, borderRadius: radius.sm, padding: space[3] }}>
                  <Text style={[ty.small, { color: color.state.warning }]}>{i.warning}</Text>
                </View>
              )}
            </Pressable>
          </Animated.View>
        ))}
      </ScrollView>

      <Modal visible={!!open} transparent animationType="none" onRequestClose={() => { if (!scanning) setOpen(null); }}>
        <Pressable accessibilityLabel="Close" onPress={() => !scanning && setOpen(null)} style={{ flex: 1, backgroundColor: overlay.scrim, justifyContent: "flex-end" }}>
          {open && (
            <Animated.View entering={sheetIn(reduce)} style={{ backgroundColor: color.surface.elevated, borderTopLeftRadius: radius.sheet, borderTopRightRadius: radius.sheet, padding: space[6], gap: space[4], alignItems: "center", maxHeight: "90%" }}>
              <View style={{ width: space[8], height: space[1], borderRadius: radius.full, backgroundColor: color.border.strong }} />
              <Orb state="waiting" size={52} />
              <Text style={[ty.h2, { textAlign: "center" }]} accessibilityRole="header">{open.title}</Text>
              <Text style={[ty.small, { textAlign: "center" }]}>{late(open) ? `Expired at ${clockTime(open.expires)}` : minutesLeft(open.expires) > 60 ? `Lapses ${clockTime(open.expires)}` : `Expires in ${formatCountdown(open.expires, now)}`}</Text>
              <ScrollView style={{ alignSelf: "stretch" }} contentContainerStyle={{ gap: space[3] }}>
                {deviceOf(open.action) && (
                  <View style={{ backgroundColor: color.bg.raised, borderRadius: radius.bubble, padding: space[4], gap: space[2] }}>
                    <Text style={ty.caption}>DEVICE</Text>
                    <Text style={ty.small}>{deviceOf(open.action)}</Text>
                  </View>
                )}
                {open.action && (
                  <View style={{ backgroundColor: color.bg.raised, borderRadius: radius.bubble, padding: space[4], gap: space[2] }}>
                    <Text style={ty.caption}>ACTION</Text>
                    <Text style={ty.small}>{verbOf(open.title, open.action)}</Text>
                  </View>
                )}
                {detailsOf(open.action).length > 0 && (
                  <Pressable accessibilityRole="button" accessibilityState={{ expanded: details }} accessibilityLabel="Details" onPress={() => setDetails(!details)} style={{ gap: space[2] }}>
                    <Text style={[ty.caption, { color: color.accent.text }]}>{details ? "Hide details" : "Details"}</Text>
                    {details && detailsOf(open.action).map((line) => <Text key={line} style={line.startsWith("{") ? ty.mono : ty.small}>{line}</Text>)}
                  </Pressable>
                )}
                {open.warning && (
                  <View style={{ backgroundColor: color.state.warningSubtle, borderRadius: radius.bubble, padding: space[4] }}>
                    <Text style={[ty.small, { color: color.state.warning }]}>{open.warning}</Text>
                  </View>
                )}
              </ScrollView>
              {!late(open) && (
                <>
                  <View style={{ flexDirection: "row", gap: space[3], alignSelf: "stretch" }}>
                    <Button title="Reject" tone="danger" style={{ flex: 1 }} disabled={scanning} onPress={() => void choose(open, "reject")} />
                    <Button title="Approve" icon={ScanFace} style={{ flex: 1 }} disabled={scanning} onPress={() => void choose(open, "approve")} />
                  </View>
                  <Text style={[ty.caption, { textAlign: "center" }]}>{SIGNED_BY_PHONE}</Text>
                  <Text style={[ty.caption, { textAlign: "center" }]}>Both buttons ask for Face ID. Reject is signed too.</Text>
                </>
              )}
            </Animated.View>
          )}
          {scanning && (
            <View pointerEvents="none" style={{ position: "absolute", top: 0, bottom: 0, left: 0, right: 0, alignItems: "center", justifyContent: "center" }}>
              <View style={{ width: 150, height: 150, borderRadius: radius.sheet, backgroundColor: color.surface.elevated, alignItems: "center", justifyContent: "center" }}>
                <ScanFace size={64} color={color.accent.text} strokeWidth={1.5} />
              </View>
            </View>
          )}
        </Pressable>
      </Modal>
    </Screen>
  );
}

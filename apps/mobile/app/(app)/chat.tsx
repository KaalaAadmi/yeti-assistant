import { fetch as streamingFetch } from "expo/fetch";
import { sendMessage } from "@yeti/api-client";
import { Mic, SendHorizontal } from "lucide-react-native";
import { useEffect, useRef, useState, useMemo } from "react";
import { FlatList, Keyboard, KeyboardAvoidingView, Linking, Platform, Pressable, Text, TextInput, View } from "react-native";
import Animated from "react-native-reanimated";
import { linkParts } from "@yeti/api-client";

import { Orb } from "../../src/Orb";
import { StatusCard } from "../../src/StatusCard";
import { MicButton, TalkStatus, useTalk } from "../../src/talk";
import { OutfitView, VerdictView } from "../../src/OutfitView";
import { RoutineCardView } from "../../src/RoutineCardView";
import { useLive } from "../../src/live";
import { rise, useReduceMotion } from "../../src/motion";
import { useSession } from "../../src/session";
import { color, radius, space, ty } from "../../src/theme";
import { Banner, IconButton, Screen } from "../../src/ui";
import { type Message, useChat } from "../../src/useChat";

const SUGGESTIONS = ["When should I leave?", "Lights off downstairs", "Add oat milk", "What's on tonight?"];
const SOURCE = "Geist_400Regular";

function Bubble({ m, onRetry, live, onContinue }: { m: Message; onRetry: (text: string, replace: string, spoken?: boolean) => void; live: boolean; onContinue?: () => void }) {
  const reduce = useReduceMotion();
  const mine = m.from === "me";
  return (
    <Animated.View
      entering={rise(reduce)}
      style={{
        alignSelf: mine ? "flex-end" : "flex-start",
        maxWidth: mine ? 270 : 300,
        backgroundColor: mine ? color.accent.subtle : m.failed ? color.state.dangerSubtle : color.surface.card,
        borderWidth: mine ? 0 : 1,
        borderColor: m.failed ? color.state.danger : color.border.subtle,
        borderRadius: radius.bubble,
        ...(mine ? { borderBottomRightRadius: radius.bubbleTail } : { borderBottomLeftRadius: radius.bubbleTail }),
        paddingHorizontal: space[4],
        paddingVertical: space[3],
        gap: space[1],
      }}
    >
      {/* A reply that fails before core opens a turn sends no live event, so the bubble carries its own orb. */}
      {!mine && (m.failed || (!m.text && !live)) && (
        <Orb state={m.failed ? "failed" : "thinking"} size={20} label={m.failed ? "That didn't work" : "Thinking"} />
      )}
      {mine && m.voice && (
        <View accessible accessibilityRole="image" accessibilityLabel="Spoken">
          <Mic size={14} color={color.text.muted} />
        </View>
      )}
      <Text style={[ty.body, { fontFamily: SOURCE }]} selectable>
        {/* Only YETI's replies get links; they open in the phone's browser, never inside the app. */}
        {!mine && m.text
          ? linkParts(m.text).map((p, n) =>
              p.url ? (
                <Text key={n} accessibilityRole="link" onPress={() => void Linking.openURL(p.url!)} style={{ color: color.accent.text, textDecorationLine: "underline" }}>
                  {p.text}
                </Text>
              ) : (
                p.text
              ),
            )
          : m.text || "…"}
      </Text>
      {!!m.sources?.length && (
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2] }}>
          {m.sources.map((s) => (
            <Pressable
              key={s.url}
              accessibilityRole="link"
              accessibilityLabel={s.title}
              onPress={() => void Linking.openURL(s.url)}
              style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[3], borderRadius: radius.full, borderWidth: 1, borderColor: color.border.subtle, maxWidth: "100%" }}
            >
              <Text style={ty.small} numberOfLines={1}>{s.title}</Text>
            </Pressable>
          ))}
        </View>
      )}
      {m.queued && <Text style={ty.caption}>Queued · sends when connected</Text>}
      {m.cutOff && <Text style={ty.caption}>Cut off</Text>}
      {m.cutOff && onContinue && (
        <Pressable accessibilityRole="button" accessibilityLabel="Continue" onPress={onContinue} style={{ minHeight: 44, justifyContent: "center" }}>
          <Text style={[ty.small, { color: color.accent.text }]}>Continue</Text>
        </Pressable>
      )}
      {m.cards?.map((c, n) => (c.kind === "routine" ? <RoutineCardView key={c.approval_id} card={c} /> : c.kind === "verdict" ? <VerdictView key={n} check={c} /> : <OutfitView key={n} outfit={c} />))}
      {m.demo && <Text style={ty.caption}>(demo data)</Text>}
      {m.failed && m.retry && (
        <Pressable accessibilityRole="button" accessibilityLabel="Try again" onPress={() => onRetry(m.retry!, m.id, m.voice)} style={{ minHeight: 44, justifyContent: "center" }}>
          <Text style={[ty.small, { color: color.accent.text }]}>Try again</Text>
        </Pressable>
      )}
    </Animated.View>
  );
}

export default function Chat() {
  const { me, authFetch } = useSession();
  const { requests, offline } = useLive();
  const stream = useMemo(() => authFetch(streamingFetch as unknown as typeof fetch), [authFetch]);
  const chat = useChat(me!.role, offline, sendMessage, stream);
  const [draft, setDraft] = useState("");
  const list = useRef<FlatList<Message>>(null);
  const atBottom = useRef(true);
  const touching = useRef(false); // a finger is on the list, or it is still coasting from one
  const toEnd = (animated: boolean) => list.current?.scrollToEnd({ animated });
  const running = Object.values(requests);
  const guest = me!.role === "guest";

  useEffect(() => {
    // iOS announces the move before it starts ("Will"), Android after ("Did"). The list is resized then, so it goes to the end again.
    const [show, hide] = Platform.OS === "ios" ? ["keyboardWillShow", "keyboardWillHide"] : ["keyboardDidShow", "keyboardDidHide"];
    const settle = () => setTimeout(() => atBottom.current && toEnd(false), 350);
    const subs = [Keyboard.addListener(show as "keyboardWillShow", settle), Keyboard.addListener(hide as "keyboardWillHide", settle)];
    return () => subs.forEach((x) => x.remove());
  }, []);

  const submit = async (text: string, replace?: string, spoken?: boolean) => {
    if (!spoken && talking) return; // a spoken message is on its way: it goes first
    if (!spoken) {
      talk.silence();
      setDraft("");
    }
    atBottom.current = true;
    return chat.ask(text, replace, spoken);
  };
  const talk = useTalk(me!.role, (text) => submit(text, undefined, true));
  const talking = talk.state !== "idle";
  const empty = chat.messages.length === 0;

  return (
    <Screen>
      {offline && <Banner text="Can't reach YETI. Check your connection." sub="Retrying shortly." />}
      {guest && <Banner tone="info" text={`${me!.name} · guest. Chat only.`} />}
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
        {empty ? (
          <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: space[6], gap: space[3] }}>
            <Orb state="idle" size={84} />
            <Text style={[ty.h1, { textAlign: "center" }]} accessibilityRole="header">
              Morning, {me!.name.split(" ")[0]}.
            </Text>
            <Text style={[ty.small, { textAlign: "center" }]}>Ask about your day, the house or your lists.</Text>
            {!guest && (
              <View style={{ flexDirection: "row", flexWrap: "wrap", gap: space[2], justifyContent: "center", marginTop: space[3] }}>
                {SUGGESTIONS.map((s) => (
                  <Pressable
                    key={s}
                    accessibilityRole="button"
                    accessibilityLabel={s}
                    onPress={() => submit(s)}
                    style={{ minHeight: 44, justifyContent: "center", paddingHorizontal: space[4], borderRadius: radius.full, backgroundColor: color.surface.card, borderWidth: 1, borderColor: color.border.subtle }}
                  >
                    <Text style={ty.small}>{s}</Text>
                  </Pressable>
                ))}
              </View>
            )}
          </View>
        ) : (
          <FlatList
            ref={list}
            data={chat.messages}
            keyExtractor={(m) => m.id}
            renderItem={({ item, index }) => (
              <Bubble m={item} onRetry={submit} live={running.length > 0} onContinue={index === chat.messages.length - 1 && !chat.busy ? () => submit("Continue") : undefined} />
            )}
            contentContainerStyle={{ padding: space[4], gap: space[3] }}
            // atBottom follows the person's finger only. A scroll the list makes itself, while text streams in
            // faster than it can follow, must not read as "scrolled up", or the list stops following for good.
            onScrollBeginDrag={() => (touching.current = true)}
            onScroll={(e) => {
              if (!touching.current) return;
              const { layoutMeasurement, contentOffset, contentSize } = e.nativeEvent;
              atBottom.current = layoutMeasurement.height + contentOffset.y >= contentSize.height - 20;
            }}
            onMomentumScrollEnd={() => (touching.current = false)}
            onScrollEndDrag={(e) => {
              const { layoutMeasurement, contentOffset, contentSize } = e.nativeEvent;
              atBottom.current = layoutMeasurement.height + contentOffset.y >= contentSize.height - 20;
              if (!e.nativeEvent.velocity || Math.abs(e.nativeEvent.velocity.y) < 0.05) touching.current = false;
            }}
            scrollEventThrottle={16}
            onContentSizeChange={() => {
              if (atBottom.current) toEnd(false);
            }}
            // The keyboard shrinks the list without changing its content, so this is what keeps the newest bubble in view.
            onLayout={() => {
              if (atBottom.current) toEnd(false);
            }}
            keyboardShouldPersistTaps="handled"
            ListFooterComponent={<View style={{ gap: space[3] }}>{running.map((r) => <StatusCard key={r.turn_id} request={r} />)}</View>}
          />
        )}
        {empty && running.length > 0 && <View style={{ padding: space[4], gap: space[3] }}>{running.map((r) => <StatusCard key={r.turn_id} request={r} />)}</View>}
        <TalkStatus talk={talk} />
        <View style={{ flexDirection: "row", alignItems: "center", gap: space[1], margin: space[3], paddingLeft: space[4], paddingRight: space[2], borderRadius: 24, borderWidth: 1, borderColor: color.border.strong, backgroundColor: color.surface.card }}>
          <TextInput
            accessibilityLabel="Message"
            value={draft}
            onChangeText={setDraft}
            onSubmitEditing={(e) => void submit(e?.nativeEvent?.text ?? draft)}
            placeholder="Ask YETI…"
            placeholderTextColor={color.text.muted}
            returnKeyType="send"
            multiline
            style={[ty.body, { flex: 1, minHeight: 44, maxHeight: 120, paddingVertical: space[3] }]}
          />
          <MicButton talk={talk} disabled={chat.busy || offline} />
          <IconButton
            icon={SendHorizontal}
            label="Send"
            tint={color.text.onAccent}
            size={20}
            onPress={() => void submit(draft)}
            style={{ width: 40, height: 40, minWidth: 40, minHeight: 40, borderRadius: radius.full, backgroundColor: color.accent.primary, opacity: draft.trim() && !chat.busy && !talking ? 1 : 0.5 }}
          />
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}

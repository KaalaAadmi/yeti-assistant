// Hold to talk on the phone. The recording is a file in the app's cache that is sent once and
// deleted, on every way out. Holding the mic records; with VoiceOver on, or in "tap to talk", one
// tap starts and one stops.
import { type Take, type TalkState, type VoiceState, createTalk, speak, transcribe, voiceState } from "@yeti/api-client";
import {
  RecordingPresets,
  createAudioPlayer,
  getRecordingPermissionsAsync,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
} from "expo-audio";
import { fetch as expoFetch } from "expo/fetch";
import { Directory, File, Paths } from "expo-file-system";
import { useFocusEffect } from "expo-router";
import * as SecureStore from "expo-secure-store";
import { Mic, Square } from "lucide-react-native";
import { useCallback, useEffect, useRef, useState } from "react";
import { AccessibilityInfo, AppState, Text, View } from "react-native";

import { API_URL } from "./config";
import { useSession } from "./session";
import { Orb } from "./Orb";
import { color, radius, space, ty } from "./theme";
import { IconButton } from "./ui";

export const TAP_KEY = "yeti.tap-to-talk";
const NOT_SET_UP = "Voice isn't set up here.";
const DRAG_AWAY = 60; // points from where the finger went down
// mono at 64 kbps: a full minute is about half a megabyte
const RECORDING = { ...RecordingPresets.HIGH_QUALITY, numberOfChannels: 1, bitRate: 64_000 };

const remove = (uri: string | null) => {
  if (!uri) return;
  const file = new File(uri);
  if (file.exists) file.delete();
};
/** What a killed app left behind: a recording or a spoken reply. */
function sweep() {
  try {
    const left = new Directory(Paths.cache, "ExpoAudio");
    if (left.exists) left.delete();
    remove(new File(Paths.cache, REPLY).uri);
  } catch {
    // nothing to sweep is not a failure
  }
}
const REPLY = "yeti-reply.mp3";
const quiet = () => setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }); // or sound goes to the earpiece

export function useTalk(role: string, ask: (text: string) => Promise<string | undefined>) {
  const { authFetch } = useSession();
  const server = () => ({ baseUrl: API_URL, fetchImpl: authFetch(expoFetch as unknown as typeof fetch) });
  const recorder = useAudioRecorder(RECORDING);
  const [state, setState] = useState<TalkState>("idle");
  const [note, setNote] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [tap, setTap] = useState(false);
  const voice = useRef<VoiceState | null>(null);
  const asking = useRef(ask);
  asking.current = ask;
  const player = useRef<{ remove: () => void; uri: string } | null>(null);
  const turn = useRef(0); // moves on whenever what was about to be said no longer should be

  const silence = useCallback(() => {
    turn.current++;
    const now = player.current;
    player.current = null;
    if (now) {
      now.remove();
      remove(now.uri);
    }
    setPlaying(false);
  }, []);

  async function open(): Promise<Take<File> | "denied" | "granted"> {
    const have = await getRecordingPermissionsAsync();
    if (!have.granted) {
      // the system's question ends the hold, so nothing is recorded until the next one
      const got = have.canAskAgain ? await requestRecordingPermissionsAsync() : have;
      return got.granted ? "granted" : "denied";
    }
    let ended: Promise<void> | null = null;
    let uri: string | null = null;
    const end = () =>
      (ended ??= (async () => {
        try {
          await recorder.stop();
          uri ??= recorder.uri;
        } finally {
          await quiet();
        }
      })());
    try {
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      uri = recorder.uri;
      recorder.record();
    } catch (error) {
      await quiet();
      remove(uri);
      throw error;
    }
    return {
      stop: async () => {
        await end();
        return new File(uri!);
      },
      discard: async () => {
        await end().catch(() => {});
        remove(uri);
      },
    };
  }

  // one machine for the life of the screen; `open` only touches the recorder, which is stable
  const talk = useRef<ReturnType<typeof createTalk<File>> | null>(null);
  talk.current ??= createTalk<File>({
    open,
    send: (file, ms) => transcribe(role, file as unknown as Blob, "talk.m4a", ms, server()),
    said: (text) => {
      const mine = turn.current;
      void asking.current(text).then((spoken) => {
        if (spoken) void say(spoken, mine);
      });
    },
    note: setNote,
    state: setState,
  });

  /** Read a reply aloud, if a voice is set up and nothing has happened since `mine` was taken. */
  async function say(text: string, mine: number) {
    if (!voice.current?.speak || mine !== turn.current) return;
    const response = await speak(role, text, server());
    if (!response || mine !== turn.current) return;
    const sound = new Uint8Array(await response.arrayBuffer());
    if (mine !== turn.current) return;
    const file = new File(Paths.cache, REPLY);
    try {
      file.create({ overwrite: true });
      file.write(sound);
      const it = createAudioPlayer(file.uri);
      player.current = { remove: () => it.remove(), uri: file.uri };
      it.addListener("playbackStatusUpdate", (status) => status.didJustFinish && silence());
      setPlaying(true);
      it.play();
    } catch {
      remove(file.uri); // it can still be read
      silence();
    }
  }

  const stopAll = useCallback(() => {
    talk.current?.cancel();
    silence();
  }, [silence]);

  useEffect(() => {
    sweep();
    void voiceState(role, server()).then((got) => (voice.current = got));
    // not "inactive": the microphone question itself makes the app inactive
    const away = AppState.addEventListener("change", (now) => now === "background" && stopAll());
    return () => {
      away.remove();
      stopAll();
    };
  }, [role, stopAll]);

  useFocusEffect(
    useCallback(() => {
      void SecureStore.getItemAsync(TAP_KEY).then(async (saved) => setTap(saved === "1" || (await AccessibilityInfo.isScreenReaderEnabled())));
      const reader = AccessibilityInfo.addEventListener("screenReaderChanged", (on) => on && setTap(true));
      return () => {
        reader?.remove();
        stopAll(); // leaving the screen never leaves the microphone or the voice on
      };
    }, [stopAll]),
  );

  async function start() {
    silence();
    if (!voice.current?.listen) {
      // asked again, so a model mapped since then is found. This press never records: it may be over.
      const got = (voice.current = await voiceState(role, server()));
      return setNote(!got ? "I can't reach YETI right now." : got.listen ? "Ready. Hold the mic again to talk." : NOT_SET_UP);
    }
    await talk.current?.start();
  }

  return { state, note, playing, tap, start, stop: () => void talk.current?.stop(), cancel: () => talk.current?.cancel(), silence };
}

export type Talk = ReturnType<typeof useTalk>;

export function MicButton({ talk, disabled }: { talk: Talk; disabled: boolean }) {
  const active = talk.state === "starting" || talk.state === "holding";
  const off = talk.state === "transcribing" || (disabled && !active);
  const from = useRef({ x: 0, y: 0 });
  const toggle = () => {
    if (off) return;
    if (active) talk.stop();
    else void talk.start();
  };
  return (
    <>
      {talk.playing && <IconButton icon={Square} label="Stop speaking" size={18} onPress={talk.silence} />}
      <View
        accessible
        accessibilityRole="button"
        accessibilityLabel={active ? "Stop and send" : "Talk"}
        accessibilityHint={talk.tap ? "Tap to talk" : "Hold to talk, drag away to cancel"}
        accessibilityState={{ disabled: off, selected: active }}
        onAccessibilityTap={toggle}
        onStartShouldSetResponder={() => !off}
        onResponderTerminationRequest={() => false}
        onResponderGrant={(e) => {
          from.current = { x: e.nativeEvent.pageX, y: e.nativeEvent.pageY };
          if (!talk.tap) void talk.start();
        }}
        onResponderRelease={(e) => {
          const away = Math.hypot(e.nativeEvent.pageX - from.current.x, e.nativeEvent.pageY - from.current.y) > DRAG_AWAY;
          if (talk.tap) {
            if (!away) toggle();
          } else if (away) talk.cancel();
          else talk.stop();
        }}
        onResponderTerminate={talk.cancel}
        style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center", borderRadius: radius.full, backgroundColor: active ? color.accent.primary : "transparent", opacity: off ? 0.5 : 1 }}
      >
        <Mic size={20} color={active ? color.text.onAccent : color.text.muted} />
      </View>
    </>
  );
}

/** What the microphone is doing, above the message box. */
export function TalkStatus({ talk }: { talk: Talk }) {
  const holding = talk.state === "holding";
  const writing = talk.state === "transcribing";
  if (!holding && !writing && !talk.note) return null;
  return (
    <View accessibilityLiveRegion="polite" style={{ flexDirection: "row", alignItems: "center", gap: space[3], marginHorizontal: space[4] }}>
      {(holding || writing) && <Orb state={holding ? "writing" : "thinking"} size={24} label={holding ? "Listening" : "Writing down what you said"} />}
      <Text style={[ty.small, { flex: 1 }]} accessibilityRole={talk.note ? "alert" : undefined}>
        {holding ? (talk.tap ? "Listening. Tap the mic to send." : "Listening. Let go to send, drag away to cancel.") : writing ? "Writing down what you said…" : talk.note}
      </Text>
    </View>
  );
}

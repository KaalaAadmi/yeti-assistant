// Hold to talk in the browser. The recording lives in memory, goes to core once and is dropped.
// Holding the button records; a keyboard or screen reader presses once to start and once to stop.
import { Mic, Square } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { authFetch } from "@/api/session";
import { CORE_URL } from "@/api/client";
import type { Me } from "@/session";
import { type Take, type TalkState, type VoiceState, createTalk, speak, transcribe, voiceState } from "@yeti/api-client";
import { Orb } from "./Orb";

export const TAP_KEY = "yeti.tapToTalk";
const NOT_SET_UP = "Voice isn't set up here.";

export async function openRecorder(): Promise<Take<Blob> | "denied" | "granted"> {
  // asked first: a hold that outlasts the browser's permission question must not record
  const before = await navigator.permissions?.query({ name: "microphone" as PermissionName }).catch(() => null);
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
  } catch (error) {
    const name = (error as Error).name;
    if (name === "NotAllowedError" || name === "SecurityError") return "denied";
    throw error;
  }
  const close = () => stream.getTracks().forEach((track) => track.stop());
  if (before?.state === "prompt") {
    close();
    return "granted";
  }
  const mimeType = ["audio/webm", "audio/mp4"].find((type) => MediaRecorder.isTypeSupported(type));
  let chunks: Blob[] = [];
  let recorder: MediaRecorder;
  try {
    recorder = new MediaRecorder(stream, { ...(mimeType ? { mimeType } : {}), audioBitsPerSecond: 64_000 });
    recorder.ondataavailable = (event) => chunks.push(event.data);
    recorder.start();
  } catch (error) {
    close();
    throw error;
  }
  return {
    stop: () =>
      new Promise<Blob>((done) => {
        const over = () => {
          close(); // the microphone goes off now, not when the words come back
          done(new Blob(chunks, { type: recorder.mimeType || mimeType }));
        };
        if (recorder.state === "inactive") return over(); // unplugged mid-hold: no event will come
        recorder.onstop = over;
        recorder.stop();
      }),
    discard: () => {
      if (recorder.state !== "inactive") recorder.stop();
      close();
      chunks = [];
    },
  };
}

export function useVoice(me: Me, onSaid: (text: string) => void) {
  const [state, setState] = useState<TalkState>("idle");
  const [note, setNote] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const voice = useRef<VoiceState | null>(null);
  const said = useRef(onSaid);
  said.current = onSaid;
  const player = useRef<{ audio: HTMLAudioElement; url: string } | null>(null);
  const turn = useRef(0); // moves on whenever what was about to be said no longer should be

  const silence = useCallback(() => {
    turn.current++;
    player.current?.audio.pause();
    if (player.current) URL.revokeObjectURL(player.current.url);
    player.current = null;
    setPlaying(false);
  }, []);

  const talk = useRef<ReturnType<typeof createTalk<Blob>> | null>(null);
  talk.current ??= createTalk<Blob>({
    open: openRecorder,
    send: (audio, ms) => transcribe(me.role, audio, audio.type.includes("mp4") ? "talk.m4a" : "talk.webm", ms, { baseUrl: CORE_URL, fetchImpl: authFetch }),
    said: (text) => said.current(text),
    note: setNote,
    state: setState,
  });

  const stopAll = useCallback(() => {
    talk.current?.cancel();
    silence();
  }, [silence]);

  useEffect(() => {
    void voiceState(me.role, { baseUrl: CORE_URL, fetchImpl: authFetch }).then((got) => (voice.current = got));
    const hidden = () => document.hidden && stopAll();
    document.addEventListener("visibilitychange", hidden);
    return () => {
      document.removeEventListener("visibilitychange", hidden);
      stopAll();
    };
  }, [me.role, stopAll]);

  async function start() {
    silence();
    if (typeof MediaRecorder === "undefined" || !navigator.mediaDevices?.getUserMedia) return setNote("This browser can't record audio.");
    if (!voice.current?.listen) {
      // asked again, so a model mapped since then is found. This press never records: it may be over.
      const got = (voice.current = await voiceState(me.role, { baseUrl: CORE_URL, fetchImpl: authFetch }));
      return setNote(!got ? "I can't reach YETI right now." : got.listen ? "Ready. Hold the mic again to talk." : NOT_SET_UP);
    }
    await talk.current?.start();
  }

  /** Read a reply aloud, if a voice is set up and nothing has happened since `mine` was taken. */
  const say = useCallback(
    async (text: string, mine: number) => {
      if (!voice.current?.speak || mine !== turn.current) return;
      const response = await speak(me.role, text, { baseUrl: CORE_URL, fetchImpl: authFetch });
      if (!response || mine !== turn.current) return;
      const sound = await response.blob();
      if (mine !== turn.current) return;
      const url = URL.createObjectURL(sound);
      const audio = new Audio(url);
      player.current = { audio, url };
      audio.onended = silence;
      setPlaying(true);
      await audio.play().catch(silence); // a browser may refuse to play: then the reply is read
    },
    [me.role, silence],
  );

  return { state, note, playing, start, stop: () => void talk.current?.stop(), cancel: () => talk.current?.cancel(), silence, stopAll, say, mark: () => turn.current };
}

export type Voice = ReturnType<typeof useVoice>;

export function MicButton({ voice, disabled }: { voice: Voice; disabled: boolean }) {
  const active = voice.state === "starting" || voice.state === "holding";
  const tapMode = () => localStorage.getItem(TAP_KEY) === "1";
  const toggle = () => (active ? voice.stop() : void voice.start());
  return (
    <>
      {voice.playing && (
        <button type="button" aria-label="Stop speaking" onClick={voice.silence}>
          <Square size={16} aria-hidden="true" />
        </button>
      )}
      <button
        type="button"
        className={`mic ${active ? "live" : ""}`}
        aria-label={active ? "Stop and send" : "Talk"}
        title={tapMode() ? "Click to talk" : "Hold to talk"}
        aria-pressed={active}
        disabled={voice.state === "transcribing" || (disabled && !active)}
        onPointerDown={(e) => {
          if (tapMode() || e.button !== 0) return;
          e.currentTarget.setPointerCapture?.(e.pointerId);
          void voice.start();
        }}
        onPointerUp={(e) => {
          if (tapMode() || e.button !== 0) return;
          const box = e.currentTarget.getBoundingClientRect();
          const away = e.clientX < box.left - 40 || e.clientX > box.right + 40 || e.clientY < box.top - 40 || e.clientY > box.bottom + 40;
          if (away) voice.cancel();
          else voice.stop();
        }}
        onPointerCancel={voice.cancel}
        onContextMenu={(e) => e.preventDefault()}
        // a click with no pointer behind it is a keyboard or a screen reader; a pointer's own click is ignored above
        onClick={(e) => (tapMode() || e.detail === 0) && toggle()}
      >
        <Mic size={18} aria-hidden="true" />
      </button>
    </>
  );
}

/** What the microphone is doing, above the message box. */
export function TalkStatus({ voice }: { voice: Voice }) {
  const busy = voice.state === "holding" || voice.state === "transcribing";
  if (!busy && !voice.note) return null;
  return (
    <p role="status" className="talk-status">
      {voice.state === "holding" && (
        <>
          <Orb state="writing" size={24} label="Listening" /> Listening. Let go to send, drag away to cancel.
        </>
      )}
      {voice.state === "transcribing" && (
        <>
          <Orb state="thinking" size={24} label="Writing down what you said" /> Writing down what you said…
        </>
      )}
      {!busy && voice.note}
    </p>
  );
}

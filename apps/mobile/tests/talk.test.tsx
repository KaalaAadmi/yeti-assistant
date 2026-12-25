import { act, fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json, sse, refusal } from "./fakeCore";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));
// The recorder, the player and the files are native: each is a record of what was asked of it.
jest.mock("expo-audio", () => {
  const mic = { granted: true, canAskAgain: true };
  const recorder = { uri: "file:///cache/take.m4a", prepareToRecordAsync: jest.fn(async () => {}), record: jest.fn(), stop: jest.fn(async () => {}) };
  const player = { play: jest.fn(), remove: jest.fn(), addListener: jest.fn() };
  return {
    __mic: mic,
    __recorder: recorder,
    __player: player,
    RecordingPresets: { HIGH_QUALITY: {} },
    useAudioRecorder: () => recorder,
    createAudioPlayer: jest.fn(() => player),
    getRecordingPermissionsAsync: jest.fn(async () => ({ ...mic })),
    requestRecordingPermissionsAsync: jest.fn(async () => ({ granted: (mic.granted = true) })),
    setAudioModeAsync: jest.fn(async () => {}),
  };
});
jest.mock("expo-file-system", () => {
  const files = new Set<string>();
  class File extends Blob {
    uri: string;
    constructor(...parts: string[]) {
      super(["sound"]);
      this.uri = parts.join("/");
    }
    get exists() {
      return files.has(this.uri);
    }
    create() {
      files.add(this.uri);
    }
    write() {}
    delete() {
      files.delete(this.uri);
    }
  }
  class Directory {
    uri: string;
    constructor(...parts: string[]) {
      this.uri = parts.join("/");
    }
    get exists() {
      return [...files].some((f) => f.startsWith(this.uri));
    }
    delete() {
      for (const f of files) if (f.startsWith(this.uri)) files.delete(f);
    }
  }
  return { __files: files, File, Directory, Paths: { cache: "file:///cache" } };
});

const audio = jest.requireMock("expo-audio");
const files: Set<string> = jest.requireMock("expo-file-system").__files;
const TAKE = "file:///cache/take.m4a";
const done: S["ChatDone"] = { turn_id: "t", conversation_id: "c1", data_class: "public", demo: false, status: "ok", cut_off: false, spoken: "Done.", sources: [] };

let voice = { listen: true, speak: false };
let dataClass = "public";
let heard = () => json({ text: "lights off", duration_ms: 900 });

beforeEach(() => {
  jest.clearAllMocks();
  voice = { listen: true, speak: false };
  dataClass = "public";
  heard = () => json({ text: "lights off", duration_ms: 900 });
  audio.__mic.granted = true;
  files.clear();
  audio.__recorder.prepareToRecordAsync.mockImplementation(async () => void files.add(TAKE));
});

async function open() {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  const core = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/devices": () => json([]),
    "GET /v1/voice": () => json(voice),
    "POST /v1/voice/transcribe": () => heard(),
    "POST /v1/voice/speak": () => new Response("mp3"),
    "POST /v1/chat": () => sse(`event: text\ndata: {"text": "All off."}\n\n`, `event: done\ndata: ${JSON.stringify({ ...done, data_class: dataClass })}\n\n`),
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: "/chat" });
  jest.useRealTimers();
  const mic = await screen.findByLabelText("Talk");
  await act(async () => {}); // the voice state has arrived
  return { core, mic };
}
const paths = (core: ReturnType<typeof fakeCore>) => core.calls.map((c) => c.path).filter((p) => p.startsWith("/v1/voice/") || p === "/v1/chat");
const at = (pageX: number) => ({ nativeEvent: { pageX, pageY: 0 } });
const wait = (ms: number) => act(() => new Promise<void>((r) => setTimeout(r, ms)));
async function press(mic: Parameters<typeof fireEvent>[0], to = 0, ms = 600) {
  await fireEvent(mic, "responderGrant", at(0));
  await wait(ms);
  await fireEvent(screen.getByLabelText("Stop and send"), "responderRelease", at(to));
  await wait(20);
}

it("holding the mic sends what was said as your own message and deletes the recording", async () => {
  const { core, mic } = await open();
  await press(mic);
  expect(await screen.findByText("lights off")).toBeTruthy();
  expect(screen.getByLabelText("Spoken")).toBeTruthy();
  expect(await screen.findByText(/All off\./)).toBeTruthy();
  expect(core.calls.find((c) => c.path === "/v1/chat")?.body).toEqual({ message: "lights off", conversation_id: null, surface: "voice" });
  expect(files.size).toBe(0);
  expect(audio.createAudioPlayer).not.toHaveBeenCalled(); // no voice mapped: the reply is text only
});

it("dragging away cancels, and the recording is deleted unsent", async () => {
  const { core, mic } = await open();
  await press(mic, 200);
  expect(audio.__recorder.stop).toHaveBeenCalled();
  expect(paths(core)).toEqual([]);
  expect(files.size).toBe(0);
});

it("deletes the recording when core can't hear it, and says why", async () => {
  heard = () => refusal("I couldn't hear that just now. Please try again.", 502);
  const { core, mic } = await open();
  await press(mic);
  expect(await screen.findByText(/couldn't hear that/)).toBeTruthy();
  expect(paths(core)).toEqual(["/v1/voice/transcribe"]);
  expect(files.size).toBe(0);
});

it("says voice isn't set up, without touching the microphone", async () => {
  voice = { listen: false, speak: false };
  const { mic } = await open();
  await fireEvent(mic, "responderGrant", at(0));
  expect(await screen.findByText("Voice isn't set up here.")).toBeTruthy();
  expect(audio.getRecordingPermissionsAsync).not.toHaveBeenCalled();
});

it("records nothing on the hold that asked for the microphone", async () => {
  audio.__mic.granted = false;
  const { mic } = await open();
  await fireEvent(mic, "responderGrant", at(0));
  expect(await screen.findByText(/Hold the mic again/)).toBeTruthy();
  expect(audio.__recorder.record).not.toHaveBeenCalled();
});

it("with VoiceOver's tap, one starts and the next stops and sends", async () => {
  const { core, mic } = await open();
  await fireEvent(mic, "accessibilityTap");
  await wait(600);
  await fireEvent(screen.getByLabelText("Stop and send"), "accessibilityTap");
  await waitFor(() => expect(paths(core)).toContain("/v1/chat"));
});

it("in tap to talk, a tap starts and another stops", async () => {
  await SecureStore.setItemAsync("yeti.tap-to-talk", "1");
  const { core, mic } = await open();
  await fireEvent(mic, "responderGrant", at(0));
  await fireEvent(mic, "responderRelease", at(0));
  await wait(600);
  expect(screen.getByText("Listening. Tap the mic to send.")).toBeTruthy();
  const stop = screen.getByLabelText("Stop and send");
  await fireEvent(stop, "responderGrant", at(0));
  await fireEvent(stop, "responderRelease", at(0));
  await waitFor(() => expect(paths(core)).toContain("/v1/chat"));
  await SecureStore.deleteItemAsync("yeti.tap-to-talk");
});

it("with a voice set up the reply plays, a tap stops it and the sound file is deleted", async () => {
  voice = { listen: true, speak: true };
  const { mic } = await open();
  await press(mic);
  const stop = await screen.findByLabelText("Stop speaking");
  expect(audio.__player.play).toHaveBeenCalled();
  expect(files.has("file:///cache/yeti-reply.mp3")).toBe(true);
  await fireEvent.press(stop);
  expect(audio.__player.remove).toHaveBeenCalled();
  expect(files.size).toBe(0);
});

it("letting go while core is still being asked about voice never opens the microphone", async () => {
  voice = { listen: false, speak: false };
  const { mic } = await open();
  voice = { listen: true, speak: false }; // mapped since the app opened: this press has to ask again
  await fireEvent(mic, "responderGrant", at(0));
  await fireEvent(mic, "responderRelease", at(0));
  expect(await screen.findByText("Ready. Hold the mic again to talk.")).toBeTruthy();
  expect(audio.__recorder.record).not.toHaveBeenCalled();
});

it("deletes what a killed app left in the cache", async () => {
  files.add("file:///cache/ExpoAudio/recording-old.m4a");
  files.add("file:///cache/yeti-reply.mp3");
  await open();
  expect(files.size).toBe(0);
});

it("a private reply is shown, never read aloud", async () => {
  voice = { listen: true, speak: true };
  dataClass = "private";
  const { core, mic } = await open();
  await press(mic);
  expect(await screen.findByText(/All off\./)).toBeTruthy();
  await wait(50);
  expect(paths(core)).not.toContain("/v1/voice/speak");
});

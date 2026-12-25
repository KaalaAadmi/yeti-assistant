import type { Body } from "@yeti/api-client";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { Chat } from "./Chat";
import { TAP_KEY } from "./Talk";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("./Requests", () => ({ Requests: () => null }));

const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const done: S["ChatDone"] = { turn_id: "t", conversation_id: "c1", data_class: "public", demo: false, status: "ok", cut_off: false, spoken: "Done.", sources: [] };

let voice = { listen: true, speak: false };
let dataClass = "public";
let heard = () => json({ text: "lights off", duration_ms: 900 });
let asked: { path: string; body?: unknown }[];
let tracks: { stop: ReturnType<typeof vi.fn> };
let microphone: ReturnType<typeof vi.fn>;
let played: ReturnType<typeof vi.fn>;
let paused: ReturnType<typeof vi.fn>;

class Recorder {
  static isTypeSupported = (type: string) => type === "audio/webm";
  static last?: Recorder;
  constructor() {
    Recorder.last = this;
  }
  state = "inactive";
  mimeType = "audio/webm";
  onstop?: () => void;
  ondataavailable?: (e: { data: Blob }) => void;
  start() {
    this.state = "recording";
  }
  stop() {
    if (this.state === "inactive") return; // a real one sends no second stop event
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob(["sound"]) });
    this.onstop?.();
  }
}

beforeEach(() => {
  voice = { listen: true, speak: false };
  dataClass = "public";
  heard = () => json({ text: "lights off", duration_ms: 900 });
  asked = [];
  localStorage.clear();
  tracks = { stop: vi.fn() };
  microphone = vi.fn(async () => ({ getTracks: () => [tracks] }));
  played = vi.fn(async () => {});
  paused = vi.fn();
  vi.stubGlobal("MediaRecorder", Recorder);
  vi.stubGlobal("Audio", class { play = played; pause = paused; onended = null; });
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia: microphone } });
  URL.createObjectURL = () => "blob:x";
  URL.revokeObjectURL = () => {};
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    const path = url.pathname;
    if (path === "/v1/conversations") return json([]);
    if (path === "/v1/voice") return json(voice);
    if (path === "/v1/voice/transcribe") {
      asked.push({ path, body: init?.body });
      return heard();
    }
    if (path === "/v1/voice/speak") {
      asked.push({ path, body: JSON.parse(String(init?.body)) });
      return new Response("mp3");
    }
    if (path === "/v1/chat") {
      asked.push({ path, body: JSON.parse(String(init?.body ?? (await (input as Request).text()))) });
      return new Response(`event: text\ndata: {"text": "All off."}\n\nevent: done\ndata: ${JSON.stringify({ ...done, data_class: dataClass })}\n\n`);
    }
    return json({}, 404);
  });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const paths = () => asked.map((a) => a.path);
async function chat() {
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  const mic = await screen.findByRole("button", { name: "Talk" });
  await act(async () => {}); // the voice state has arrived
  return mic;
}
const later = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
async function press(mic: HTMLElement, ms: number, release: Partial<{ clientX: number }> = {}) {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fireEvent.pointerDown(mic, { button: 0 });
  await later(ms);
  fireEvent.pointerUp(mic, { button: 0, clientX: 0, clientY: 0, ...release });
  await later(0);
  vi.useRealTimers();
}

test("holding the mic sends what was said as your own message, marked as spoken", async () => {
  await press(await chat(), 900);
  expect(await screen.findByText("lights off")).toContainElement(screen.getByLabelText("Spoken"));
  expect(await screen.findByText(/All off\./)).toBeInTheDocument();
  expect(asked.find((a) => a.path === "/v1/chat")?.body).toEqual({ message: "lights off", conversation_id: null, surface: "voice" });
  const form = asked[0].body as FormData;
  expect(Number(form.get("duration_ms"))).toBeGreaterThanOrEqual(900); // the fake clock also creeps in real time
  expect((form.get("audio") as File).name).toBe("talk.webm");
  expect(tracks.stop).toHaveBeenCalled();
  expect(played).not.toHaveBeenCalled(); // no voice mapped: the reply is text only
});

test("dragging away cancels: nothing is sent and the microphone closes", async () => {
  await press(await chat(), 900, { clientX: 500 });
  expect(paths()).toEqual([]);
  expect(tracks.stop).toHaveBeenCalled();
});

test("where voice isn't set up, the mic says so and never asks for the microphone", async () => {
  voice = { listen: false, speak: false };
  fireEvent.pointerDown(await chat(), { button: 0 });
  expect(await screen.findByText("Voice isn't set up here.")).toBeInTheDocument();
  expect(microphone).not.toHaveBeenCalled();
});

test("a browser that refuses the microphone gets a plain message", async () => {
  microphone.mockRejectedValue(Object.assign(new Error("no"), { name: "NotAllowedError" }));
  fireEvent.pointerDown(await chat(), { button: 0 });
  expect(await screen.findByText(/YETI can't use the microphone/)).toBeInTheDocument();
});

test("a browser that cannot record says so", async () => {
  vi.stubGlobal("MediaRecorder", undefined);
  fireEvent.pointerDown(await chat(), { button: 0 });
  expect(await screen.findByText("This browser can't record audio.")).toBeInTheDocument();
});

test("core's reason is shown when it can't hear, and nothing is sent to chat", async () => {
  heard = () => json({ detail: "I couldn't hear that just now. Please try again." }, 502);
  await press(await chat(), 900);
  expect(await screen.findByText(/couldn't hear that/)).toBeInTheDocument();
  expect(paths()).toEqual(["/v1/voice/transcribe"]);
});

test("a keyboard press starts and the next one stops and sends", async () => {
  const mic = await chat();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fireEvent.click(mic, { detail: 0 });
  await later(900);
  fireEvent.click(screen.getByRole("button", { name: "Stop and send" }), { detail: 0 });
  await waitFor(() => expect(paths()).toContain("/v1/chat"));
});

test("in tap to talk, one click starts and one stops", async () => {
  localStorage.setItem(TAP_KEY, "1");
  const mic = await chat();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fireEvent.pointerDown(mic, { button: 0 });
  fireEvent.pointerUp(mic, { button: 0 });
  expect(microphone).not.toHaveBeenCalled();
  fireEvent.click(mic, { detail: 1 });
  await later(900);
  fireEvent.click(screen.getByRole("button", { name: "Stop and send" }), { detail: 1 });
  await waitFor(() => expect(paths()).toContain("/v1/chat"));
});

test("with a voice set up the reply plays, and a tap stops it", async () => {
  voice = { listen: true, speak: true };
  await press(await chat(), 900);
  const stop = await screen.findByRole("button", { name: "Stop speaking" });
  expect(asked.find((a) => a.path === "/v1/voice/speak")?.body).toEqual({ text: "Done." });
  expect(played).toHaveBeenCalled();
  fireEvent.click(stop);
  expect(paused).toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Stop speaking" })).not.toBeInTheDocument();
});

test("letting go while core is still being asked about voice never opens the microphone", async () => {
  let answer!: () => void;
  const plain = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    if (String(input instanceof Request ? input.url : input).endsWith("/v1/voice")) await new Promise<void>((go) => (answer = go));
    return plain(input, init);
  });
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  const mic = await screen.findByRole("button", { name: "Talk" });
  fireEvent.pointerDown(mic, { button: 0 });
  fireEvent.pointerUp(mic, { button: 0, clientX: 0, clientY: 0 });
  await act(async () => answer());
  expect(await screen.findByText("Ready. Hold the mic again to talk.")).toBeInTheDocument();
  expect(microphone).not.toHaveBeenCalled();
});

test("the microphone closes at release, not when the words come back", async () => {
  heard = () => new Promise<Response>(() => {}) as unknown as Response;
  await press(await chat(), 900);
  expect(screen.getByText(/Writing down what you said/)).toBeInTheDocument();
  expect(tracks.stop).toHaveBeenCalled();
});

test("a microphone that died mid-hold does not leave the button stuck", async () => {
  const mic = await chat();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  fireEvent.pointerDown(mic, { button: 0 });
  await later(900);
  Recorder.last!.state = "inactive"; // unplugged: no stop event will come
  fireEvent.pointerUp(mic, { button: 0, clientX: 0, clientY: 0 });
  await waitFor(() => expect(paths()).toContain("/v1/voice/transcribe"));
});

test("a reply silenced while its sound was arriving never plays", async () => {
  voice = { listen: true, speak: true };
  let arrive!: (blob: Blob) => void;
  const plain = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const response = await plain(input, init);
    if (String(input instanceof Request ? input.url : input).endsWith("/v1/voice/speak")) {
      return { ok: true, blob: () => new Promise<Blob>((go) => (arrive = go)) } as unknown as Response;
    }
    return response;
  });
  await press(await chat(), 900);
  await waitFor(() => expect(arrive).toBeDefined());
  fireEvent.click(screen.getByRole("button", { name: "New conversation" }));
  await act(async () => arrive(new Blob(["mp3"])));
  expect(played).not.toHaveBeenCalled();
});

test("a private reply is shown, never read aloud: the app can't know who is listening", async () => {
  voice = { listen: true, speak: true };
  dataClass = "private";
  await press(await chat(), 900);
  expect(await screen.findByText(/All off\./)).toBeInTheDocument();
  await act(async () => {});
  expect(paths()).not.toContain("/v1/voice/speak");
});

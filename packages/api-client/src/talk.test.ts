import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { type Take, createTalk } from "./talk";

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

function rig(over: { open?: () => Promise<Take | "denied" | "granted">; send?: () => Promise<string>; audio?: unknown } = {}) {
  const take = { stop: vi.fn(async () => (over.audio === undefined ? "audio" : over.audio)), discard: vi.fn(async () => {}) };
  const send = vi.fn(over.send ?? (async () => "lights off"));
  const said = vi.fn();
  const notes: (string | null)[] = [];
  const states: string[] = [];
  const talk = createTalk({ open: over.open ?? (async () => take), send, said, note: (n) => notes.push(n), state: (s) => states.push(s) });
  return { talk, take, send, said, notes, states, last: () => notes.at(-1) };
}
const held = async (ms: number) => vi.advanceTimersByTimeAsync(ms);

test("hold, release: the words are sent as said and the recording is thrown away", async () => {
  const r = rig();
  await r.talk.start();
  await held(2000);
  await r.talk.stop();
  expect(r.send).toHaveBeenCalledWith("audio", 2000);
  expect(r.said).toHaveBeenCalledWith("lights off");
  expect(r.take.discard).toHaveBeenCalled();
  expect(r.states).toEqual(["starting", "holding", "transcribing", "idle"]);
});

test("a cancel sends nothing and discards", async () => {
  const r = rig();
  await r.talk.start();
  await held(2000);
  r.talk.cancel();
  expect(r.take.discard).toHaveBeenCalled();
  await r.talk.stop();
  expect(r.send).not.toHaveBeenCalled();
});

test("a release before the recorder has started never leaves the microphone open", async () => {
  let ready!: (t: Take) => void;
  const late = { stop: vi.fn(), discard: vi.fn() };
  const r = rig({ open: () => new Promise<Take>((done) => (ready = done)) });
  const starting = r.talk.start();
  await held(0);
  await r.talk.stop();
  ready(late);
  await starting;
  expect(late.discard).toHaveBeenCalled();
  expect(r.send).not.toHaveBeenCalled();
  expect(r.states.at(-1)).toBe("idle");
});

test("a very short tap shows how to do it and sends nothing", async () => {
  const r = rig();
  await r.talk.start();
  await held(100);
  await r.talk.stop();
  expect(r.send).not.toHaveBeenCalled();
  expect(r.take.discard).toHaveBeenCalled();
  expect(r.last()).toMatch(/Hold the mic/);
});

test("it stops by itself at 60 seconds", async () => {
  const r = rig();
  await r.talk.start();
  await held(60_000);
  expect(r.send).toHaveBeenCalledWith("audio", 60_000);
});

test("nothing heard: no message is sent", async () => {
  const r = rig({ send: async () => "  " });
  await r.talk.start();
  await held(1000);
  await r.talk.stop();
  expect(r.said).not.toHaveBeenCalled();
  expect(r.last()).toBe("I didn't catch that.");
});

test("a failure to send says why, and still discards", async () => {
  const r = rig({ send: async () => Promise.reject(new Error("Voice isn't set up here.")) });
  await r.talk.start();
  await held(1000);
  await r.talk.stop();
  expect(r.last()).toBe("Voice isn't set up here.");
  expect(r.take.discard).toHaveBeenCalled();
  expect(r.states.at(-1)).toBe("idle");
});

test("cancel while transcribing drops the words", async () => {
  let answer!: (t: string) => void;
  const r = rig({ send: () => new Promise<string>((done) => (answer = done)) });
  await r.talk.start();
  await held(1000);
  const stopping = r.talk.stop();
  await held(0);
  r.talk.cancel();
  answer("lights off");
  await stopping;
  expect(r.said).not.toHaveBeenCalled();
});

test("a refused or just-granted microphone records nothing and says what to do", async () => {
  for (const [answer, words] of [["denied", /microphone/i], ["granted", /again/]] as const) {
    const r = rig({ open: async () => answer });
    await r.talk.start();
    await r.talk.stop();
    expect(r.send).not.toHaveBeenCalled();
    expect(r.last()).toMatch(words);
  }
});

test("a recorder that will not start says so", async () => {
  const r = rig({ open: async () => Promise.reject(new Error("busy")) });
  await r.talk.start();
  expect(r.last()).toMatch(/couldn't start/);
  expect(r.states.at(-1)).toBe("idle");
});

test("a second hold waits for the first recorder to be closed before opening another", async () => {
  let ready!: (t: Take) => void;
  const late = { stop: vi.fn(), discard: vi.fn() };
  const open = vi.fn(() => new Promise<Take>((done) => (ready = done)));
  const r = rig({ open });
  const first = r.talk.start();
  await held(0);
  await r.talk.stop();
  const second = r.talk.start();
  await held(0);
  expect(open).toHaveBeenCalledTimes(1);
  ready(late);
  await held(0);
  expect(late.discard).toHaveBeenCalled();
  expect(open).toHaveBeenCalledTimes(2);
  r.talk.cancel();
  ready({ stop: vi.fn(), discard: vi.fn() });
  await Promise.all([first, second]);
});

test("after a cancel, the next hold waits for that take to be closed", async () => {
  let closed!: () => void;
  const first = { stop: vi.fn(), discard: vi.fn(() => new Promise<void>((done) => (closed = done))) };
  const open = vi.fn(async () => first as Take);
  const r = rig({ open });
  await r.talk.start();
  r.talk.cancel();
  const again = r.talk.start();
  await held(0);
  expect(open).toHaveBeenCalledTimes(1);
  closed();
  await again;
  expect(open).toHaveBeenCalledTimes(2);
});

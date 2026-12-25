// Hold to talk, the part both apps share: when to record, send, cancel and clean up. Each app
// brings its own recorder. Every wait can outlast the hold, so each take has a number and a step
// that finds the number has moved on throws its work away.

export type Take<A = unknown> = {
  /** Stop recording and hand back what was recorded. */
  stop(): Promise<A>;
  /** Close the microphone and delete whatever was recorded. Safe to call twice. */
  discard(): unknown;
};

export type TalkState = "idle" | "starting" | "holding" | "transcribing";

export type TalkDeps<A> = {
  /** "denied": no microphone. "granted": the person was just asked, so the hold is over. */
  open(): Promise<Take<A> | "denied" | "granted">;
  /** The words in the recording; throws with a sentence to show. */
  send(audio: A, ms: number): Promise<string>;
  said(text: string): void;
  note(text: string | null): void;
  state(state: TalkState): void;
};

export const MAX_HOLD_MS = 60_000;
const SHORTEST_MS = 500;
export const NO_MIC = "YETI can't use the microphone. Allow it in your settings, then try again.";
const HOLD_HINT = "Hold the mic while you speak.";

export function createTalk<A>(deps: TalkDeps<A>) {
  let number = 0;
  let take: Take<A> | null = null;
  let state: TalkState = "idle";
  let since = 0;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let closing: Promise<unknown> = Promise.resolve(); // the phone has one recorder: one take opens at a time

  const to = (next: TalkState) => deps.state((state = next));

  function cancel() {
    number++;
    clearTimeout(timer);
    const dropped = take;
    take = null;
    if (dropped) closing = Promise.resolve(dropped.discard()).catch(() => {});
    if (state !== "idle") to("idle");
  }

  async function start() {
    if (state !== "idle") return;
    const mine = ++number;
    deps.note(null);
    to("starting");
    let opened: Take<A> | "denied" | "granted";
    try {
      await closing;
      if (mine !== number) return;
      const opening = deps.open();
      closing = opening.then(
        (late) => (mine !== number && typeof late !== "string" ? late.discard() : undefined),
        () => {},
      );
      opened = await opening;
    } catch {
      if (mine !== number) return;
      deps.note("The microphone couldn't start.");
      return to("idle");
    }
    if (mine !== number) return; // `closing` has thrown this take away
    if (typeof opened === "string") {
      deps.note(opened === "denied" ? NO_MIC : "Ready. Hold the mic again to talk.");
      return to("idle");
    }
    take = opened;
    since = Date.now();
    timer = setTimeout(() => void stop(), MAX_HOLD_MS);
    to("holding");
  }

  async function stop() {
    if (state === "starting") {
      cancel();
      return deps.note(HOLD_HINT);
    }
    if (state !== "holding" || !take) return;
    const mine = number;
    const current = take;
    clearTimeout(timer);
    const held = Math.min(Date.now() - since, MAX_HOLD_MS);
    if (held < SHORTEST_MS) {
      cancel();
      return deps.note(HOLD_HINT);
    }
    to("transcribing");
    try {
      const audio = await current.stop();
      if (mine !== number) return;
      const text = (await deps.send(audio, held)).trim();
      if (mine !== number) return;
      if (text) deps.said(text);
      else deps.note("I didn't catch that.");
    } catch (error) {
      if (mine === number) deps.note(error instanceof Error && error.message ? error.message : "That didn't work. Please try again.");
    } finally {
      await current.discard();
      if (mine === number) {
        take = null;
        to("idle");
      }
    }
  }

  return { start, stop, cancel };
}

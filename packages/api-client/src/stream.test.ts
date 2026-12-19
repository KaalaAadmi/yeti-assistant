import { expect, test } from "vitest";

import { readChatEvents } from "./stream";

function streamOf(...chunks: string[]) {
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(new TextEncoder().encode(c));
      controller.close();
    },
  });
}

async function collect(body: ReadableStream<Uint8Array>) {
  const out = [];
  for await (const e of readChatEvents(body)) out.push(e);
  return out;
}

const DONE = { turn_id: "t", conversation_id: "c", data_class: "personal", demo: true, status: "ok" };

test("text chunks then done", async () => {
  const body = streamOf(
    'event: text\ndata: {"text": "Hello "}\n\n',
    'event: text\ndata: {"text": "there"}\n\n',
    `event: done\ndata: ${JSON.stringify(DONE)}\n\n`,
  );
  expect(await collect(body)).toEqual([
    { type: "text", text: "Hello " },
    { type: "text", text: "there" },
    { type: "done", done: DONE },
  ]);
});

test("an event split across network chunks is still read whole", async () => {
  const whole = 'event: text\ndata: {"text": "Hi"}\n\n';
  const body = streamOf(whole.slice(0, 9), whole.slice(9, 20), whole.slice(20));
  expect(await collect(body)).toEqual([{ type: "text", text: "Hi" }]);
});

test("an error event carries the plain message", async () => {
  const body = streamOf('event: error\ndata: {"message": "Sorry, try again."}\n\n');
  expect(await collect(body)).toEqual([{ type: "error", message: "Sorry, try again." }]);
});

test("unknown events from a later milestone are ignored", async () => {
  const body = streamOf('event: step\ndata: {"label": "thinking"}\n\n', 'event: text\ndata: {"text": "ok"}\n\n');
  expect(await collect(body)).toEqual([{ type: "text", text: "ok" }]);
});

test("a cut-off reply is a done event with cut_off, after its text", async () => {
  const done = { ...DONE, cut_off: true };
  const body = streamOf('event: text\ndata: {"text": "Half"}\n\n', `event: done\ndata: ${JSON.stringify(done)}\n\n`);
  const events = await collect(body);
  expect(events).toEqual([{ type: "text", text: "Half" }, { type: "done", done }]);
});

import { expect, test, vi } from "vitest";

import { sendMessage } from "./client";
import { type LiveEvent, applyEvent, label, watchEvents } from "./events";

const base = { baseUrl: "http://core.test" };

async function all(gen: AsyncGenerator<unknown>) {
  const out = [];
  for await (const e of gen) out.push(e);
  return out;
}

test("sendMessage posts to the given base url with the dev user header", async () => {
  const fetchImpl = vi.fn(async () => new Response("event: text\ndata: {\"text\": \"hi\"}\n\n"));
  const events = await all(sendMessage("owner", "hello", null, { ...base, fetchImpl }));
  expect(events).toEqual([{ type: "text", text: "hi" }]);
  const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toBe("http://core.test/v1/chat");
  expect((init.headers as Record<string, string>)["X-Dev-User"]).toBe("owner");
});

test("an unreachable core becomes a plain error event", async () => {
  const fetchImpl = vi.fn(async () => {
    throw new TypeError("Network request failed");
  });
  expect(await all(sendMessage("owner", "x", null, { ...base, fetchImpl }))).toEqual([
    { type: "error", message: "I can't reach YETI right now. Is core running?" },
  ]);
});

test("status codes map to plain sentences", async () => {
  for (const [status, text] of [
    [401, "You are signed out. Pick who you are again."],
    [404, "That conversation isn't yours or no longer exists."],
    [500, "Something went wrong on the server. Please try again."],
  ] as const) {
    const fetchImpl = vi.fn(async () => new Response("", { status }));
    expect(await all(sendMessage("owner", "x", null, { ...base, fetchImpl }))).toEqual([{ type: "error", message: text }]);
  }
});

test("a request waiting for approval reads as waiting, and ready drops unfinished ones", () => {
  let s = applyEvent({}, { type: "request.status", turn_id: "a", status: "done", outcome: "awaiting_approval" } as LiveEvent);
  expect(label(s.a)).toBe("Waiting for your approval");
  s = applyEvent(s, { type: "request.status", turn_id: "b", status: "thinking", outcome: null } as LiveEvent);
  s = applyEvent(s, { type: "ready" });
  expect(Object.keys(s)).toEqual(["a"]);
});

test("watchEvents asks for a ticket on the base url and opens a ws url", async () => {
  const fetchImpl = vi.fn(async (_url: RequestInfo | URL) => new Response(JSON.stringify({ ticket: "T1" })));
  const open = vi.fn(() => ({ close() {} }) as unknown as WebSocket);
  const stop = watchEvents("owner", () => {}, { ...base, baseUrl: "https://core.test", fetchImpl, open });
  await vi.waitFor(() => expect(open).toHaveBeenCalled());
  expect(fetchImpl.mock.calls[0][0]).toBe("https://core.test/v1/events/ticket");
  expect(open).toHaveBeenCalledWith("wss://core.test/v1/events?ticket=T1");
  stop();
});

test("watchEvents retries after a failed ticket", async () => {
  const fetchImpl = vi
    .fn()
    .mockResolvedValueOnce(new Response("", { status: 403 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ ticket: "T2" })));
  const open = vi.fn(() => ({ close() {} }) as unknown as WebSocket);
  const stop = watchEvents("owner", () => {}, { ...base, fetchImpl, open, backoff: () => 1 });
  await vi.waitFor(() => expect(open).toHaveBeenCalledWith("ws://core.test/v1/events?ticket=T2"));
  stop();
});

test("watchEvents reports being offline when the ticket is refused", async () => {
  const fetchImpl = vi.fn(async (_url: RequestInfo | URL) => new Response("", { status: 403 }));
  const onOffline = vi.fn();
  const stop = watchEvents("owner", () => {}, { ...base, fetchImpl, onOffline, backoff: () => 100000 });
  await vi.waitFor(() => expect(onOffline).toHaveBeenCalledTimes(1));
  stop();
});

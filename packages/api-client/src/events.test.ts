import { afterEach, expect, it, vi } from "vitest";

import { watchEvents } from "./events";

afterEach(() => vi.useRealTimers());

it("comes back after its sign-in ran out without saying it is offline, unlike a dropped socket", async () => {
  vi.useFakeTimers();
  const sockets: { onclose?: (e: { code: number }) => void; close: () => void }[] = [];
  const onOffline = vi.fn();
  const stop = watchEvents("owner", () => {}, {
    baseUrl: "http://core.test",
    fetchImpl: async () => Response.json({ ticket: "t" }),
    open: () => (sockets.push({ close: () => {} }), sockets.at(-1) as unknown as WebSocket),
    onOffline,
  });
  await vi.advanceTimersByTimeAsync(0);
  sockets[0].onclose!({ code: 4402 });
  await vi.advanceTimersByTimeAsync(1000);
  expect([sockets.length, onOffline.mock.calls.length]).toEqual([2, 0]);
  sockets[1].onclose!({ code: 1006 });
  expect(onOffline).toHaveBeenCalledTimes(1);
  stop();
});

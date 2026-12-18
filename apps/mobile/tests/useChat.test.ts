import { act, renderHook, waitFor } from "@testing-library/react-native";
import { useChat } from "../src/useChat";

test("a message sent while offline is queued in memory only and drains on reconnect", async () => {
  const fakeSend = jest.fn();

  let isOffline = true;
  const { result, rerender } = await renderHook(
    ({ off }: { off: boolean }) => useChat("owner", off, fakeSend),
    { initialProps: { off: isOffline } },
  );

  await act(async () => {
    await result.current.ask("offline question 1");
    await result.current.ask("offline question 2");
  });

  expect(result.current.messages).toHaveLength(2);
  expect(result.current.messages[0]).toEqual({
    id: "q1",
    from: "me",
    text: "offline question 1",
    queued: true,
  });
  expect(result.current.messages[1]).toEqual({
    id: "q2",
    from: "me",
    text: "offline question 2",
    queued: true,
  });
  expect(fakeSend).not.toHaveBeenCalled();

  // Mock answers when online
  async function* mockStream1() {
    yield { type: "text" as const, text: "Answer 1" };
    yield { type: "done" as const, done: { conversation_id: "c1", demo: false, turn_id: "t1", data_class: "personal", status: "ok" } };
  }
  async function* mockStream2() {
    yield { type: "text" as const, text: "Answer 2" };
    yield { type: "done" as const, done: { conversation_id: "c1", demo: false, turn_id: "t2", data_class: "personal", status: "ok" } };
  }
  fakeSend
    .mockReturnValueOnce(mockStream1())
    .mockReturnValueOnce(mockStream2());

  // Bring online
  isOffline = false;
  await act(async () => {
    rerender({ off: false });
  });

  expect(fakeSend).toHaveBeenCalledWith("owner", "offline question 1", null, expect.any(Object));
  expect(result.current.messages[0].queued).toBe(false);
});

test("queued messages are sent in the order they were typed", async () => {
  // Mutation: use queue.current.pop() instead of shift() in useChat. The order flips.
  const order: string[] = [];
  const send = jest.fn((_u: string, text: string) => {
    order.push(text);
    return (async function* () {
      yield { type: "done" as const, done: { conversation_id: "c", demo: false, turn_id: text, data_class: "personal", status: "ok" } };
    })();
  });
  const { result, rerender } = await renderHook(({ off }: { off: boolean }) => useChat("owner", off, send as never), { initialProps: { off: true } });
  await act(async () => {
    await result.current.ask("first");
    await result.current.ask("second");
    await result.current.ask("third");
  });
  await act(async () => rerender({ off: false }));
  await waitFor(() => expect(order).toEqual(["first", "second", "third"]));
});

test("a queue lives in the hook only: a fresh start has no messages and nothing is stored on disk", async () => {
  // Mutation: persist the queue (AsyncStorage or SecureStore). The storage check fails.
  const SecureStore = require("expo-secure-store");
  const before = [...(SecureStore.__store as Map<string, string>).keys()];
  SecureStore.setItemAsync.mockClear();
  const first = await renderHook(() => useChat("owner", true, jest.fn() as never));
  await act(async () => {
    await first.result.current.ask("private note");
  });
  expect(first.result.current.messages).toHaveLength(1);
  first.unmount();
  const second = await renderHook(() => useChat("owner", true, jest.fn() as never));
  expect(second.result.current.messages).toHaveLength(0);
  await act(async () => {
    await Promise.resolve();
  });
  expect(SecureStore.setItemAsync).not.toHaveBeenCalled();
  expect([...(SecureStore.__store as Map<string, string>).keys()]).toEqual(before);
});

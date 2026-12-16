import { act, renderHook } from "@testing-library/react-native";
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

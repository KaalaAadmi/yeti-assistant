import { act, render, screen } from "@testing-library/react-native";
import { Text } from "react-native";
import { watchEvents } from "@yeti/api-client";

import { LiveProvider, useLive } from "../src/live";

let mockMe: { role: string; name: string } | null = { role: "owner", name: "Arnav B" };
const mockFetch = () => fetch;
jest.mock("../src/session", () => ({ useSession: () => ({ me: mockMe, authFetch: mockFetch }) }));
jest.mock("@yeti/api-client", () => ({ ...jest.requireActual("@yeti/api-client"), watchEvents: jest.fn(() => () => {}) }));

const Cards = () => {
  const { requests, offline } = useLive();
  return (
    <Text>
      cards {Object.keys(requests).length} {offline ? "offline" : "online"}
    </Text>
  );
};
const tree = () => (
  <LiveProvider>
    <Cards />
  </LiveProvider>
);

test("one person's request cards are gone before the next person sees the screen", async () => {
  const view = await render(tree());
  const emit = jest.mocked(watchEvents).mock.calls[0][1];
  await act(async () => emit({ type: "request.status", turn_id: "t1", status: "thinking" } as never));
  screen.getByText("cards 1 online");
  mockMe = null;
  await view.rerender(tree());
  mockMe = { role: "guest", name: "Gita" }; // a guest gets no stream that would replace them
  await view.rerender(tree());
  screen.getByText("cards 0 online");
});

test("the next person is not told the last one's connection is down", async () => {
  mockMe = { role: "owner", name: "Arnav B" };
  const view = await render(tree());
  const { onOffline } = jest.mocked(watchEvents).mock.calls.at(-1)![2] as { onOffline: () => void };
  await act(async () => onOffline());
  screen.getByText("cards 0 offline");
  mockMe = { role: "guest", name: "Gita" };
  await view.rerender(tree());
  screen.getByText("cards 0 online");
});

import { fireEvent, screen } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";
import type { components } from "@yeti/api-client";

import { fakeCore, json, refusal } from "./fakeCore";

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

type S = components["schemas"];
const PEOPLE: S["PersonName"][] = [
  { id: "u-arnav", display_name: "Arnav", role: "owner" },
  { id: "u-priya", display_name: "Priya", role: "partner" },
  { id: "u-marco", display_name: "Marco", role: "flatmate" },
];
const bed: S["RoomOut"] = { id: "bed", ha_area_id: "Bedroom", name: "Bedroom", private_to: null, access: [], devices: [] };
let core: ReturnType<typeof fakeCore>;

async function open(role: string, room: S["RoomOut"], myId: string, refuse = false) {
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role, name: "X" }));
  const me: S["MeOut"] = { id: myId, display_name: "X", role, personality: "composed", address: null, discord_linked: false, via_tailscale: true };
  const ref: S["RoomRef"] = { id: room.id, ha_area_id: room.ha_area_id, name: room.name, private_to: room.private_to, access: [] };
  const change = () => (refuse ? refusal("no", 403) : json(ref));
  core = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/me": () => json(me),
    "GET /v1/home/rooms": () => json([room]),
    "GET /v1/home/people": () => json(PEOPLE),
    "PATCH /v1/home/rooms/:id": change,
    "PUT /v1/home/rooms/:id/access": change,
    "DELETE /v1/home/rooms/:id/access/:person": change,
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: "/home" });
  jest.useRealTimers();
  await screen.findByText(/BEDROOM/);
}
const sent = () => core.calls.filter((c) => c.path.startsWith("/v1/home/rooms/")).map((c) => [c.method, c.path, c.body]);
const press = (name: string) => fireEvent.press(screen.getByRole("button", { name }));

test("the owner makes a room private to someone, and shared again", async () => {
  await open("owner", bed, "u-arnav");
  await press("Who can use Bedroom");
  await fireEvent.press(await screen.findByRole("radio", { name: "Private to Priya" }));
  await fireEvent.press(screen.getByRole("radio", { name: "Everyone" }));
  expect(sent()).toEqual([
    ["PATCH", "/v1/home/rooms/bed", { private_to: "u-priya" }],
    ["PATCH", "/v1/home/rooms/bed", { private_to: null }],
  ]);
});

test("a private room says who is in it, and its person adds and removes others", async () => {
  await open("flatmate", { ...bed, private_to: "u-marco", access: ["u-priya"] }, "u-marco");
  expect(await screen.findByText("Private to Marco, Priya")).toBeTruthy();
  await press("Who can use Bedroom");
  expect(screen.queryByRole("radio", { name: "Everyone" })).toBeNull(); // only the owner says whose it is
  await fireEvent.press(screen.getByRole("checkbox", { name: "Priya is in Bedroom" }));
  await fireEvent.press(screen.getByRole("checkbox", { name: "Arnav is in Bedroom" }));
  expect(sent()).toEqual([
    ["DELETE", "/v1/home/rooms/bed/access/u-priya", undefined],
    ["PUT", "/v1/home/rooms/bed/access", { user_id: "u-arnav" }],
  ]);
});

test("anyone else has no control over a room", async () => {
  await open("flatmate", bed, "u-marco");
  expect(screen.queryByRole("button", { name: "Who can use Bedroom" })).toBeNull();
});

test("a refused change says so", async () => {
  await open("owner", bed, "u-arnav", true);
  await press("Who can use Bedroom");
  await fireEvent.press(await screen.findByRole("radio", { name: "Private to Priya" }));
  expect(await screen.findByText("That change didn’t save.")).toBeTruthy();
});

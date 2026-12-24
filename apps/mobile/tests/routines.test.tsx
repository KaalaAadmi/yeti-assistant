import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json, sse, refusal } from "./fakeCore";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0, on: () => () => {} }),
}));

const lamp: S["DeviceOut"] = { name: "Floor Lamp", domain: "light", state: "on", area: "Living Room", brightness: 30 };
const ROOMS: S["RoomOut"][] = [{ id: "l", ha_area_id: "l", name: "Living Room", private_to: null, access: [], devices: [lamp] }];
const saved: S["HomeRoutineOut"] = {
  id: "r1",
  definition: { name: "Wind down", trigger: { type: "time", at: "22:30", offset_minutes: 0, minutes_before: 0 }, days: "every", steps: [{ device: "Floor Lamp", action: "off" }], only_if_home: false },
  summary: "“Wind down”, every day at 22:30: Floor Lamp off.",
  scope: "own",
  enabled: true,
};

let sent: { path: string; body: any }[];

const decided = (over: Partial<S["ApprovalOut"]>): S["ApprovalOut"] => ({
  id: "a1", summary: "Save a routine", category: "other", area: null, status: "pending", expires_at: "2026-12-22T22:00:00Z",
  requested_by: "1", approver_id: "1", action: null, decided_device: null, outcome: null, result: null, ...over,
});

async function open(url: string, own = true, routines: S["HomeRoutineOut"][] = [saved], more: Record<string, () => Response> = {}) {
  sent = [];
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role: "owner", name: "Arnav" }));
  await SecureStore.setItemAsync("yeti.device-id", "dev-1");
  const record = (answer: () => Response) => (u: URL, body: unknown) => {
    sent.push({ path: u.pathname, body });
    return answer();
  };
  global.fetch = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/home/rooms": () => json(ROOMS),
    "GET /v1/home/routines": () => json({ routines, waiting: [] } satisfies S["HomeRoutinesOut"]),
    "POST /v1/home/routines": record(() => json({ approval_id: "a1", own, expires_at: "2026-12-22T22:00:00Z" } satisfies S["RoutineAsked"], 201)),
    "PATCH /v1/home/routines/:id": record(() => json(saved)),
    "DELETE /v1/home/routines/:id": record(() => new Response(null, { status: 204 })),
    "POST /v1/home/routines/:id/run": record(() => json({ demo: true } satisfies S["RoutineRan"])),
    "GET /v1/approvals/:id/device-challenge": () => json({ device_id: "d1", nonce: "n", message: "m", expires_in: 60 }),
    "POST /v1/approvals/:id/decision": record(() => json({ ran: true, approval: decided({ status: "approved", outcome: "ran", result: "Saved the routine “Wind down”." }) })),
    ...more,
  }).impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
}

test("the list shows each routine and switches it off", async () => {
  await open("/routines");
  expect(await screen.findByText("every day at 22:30: Floor Lamp off.")).toBeTruthy();
  await fireEvent(screen.getByLabelText("Wind down on"), "valueChange", false);
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/home/routines/r1", body: { enabled: false } }));
});

test("a routine for your own room is saved with this phone's key", async () => {
  await open("/light?name=Floor%20Lamp", true, []);
  await fireEvent.press(await screen.findByLabelText("Make a routine with this light"));
  await fireEvent.changeText(await screen.findByLabelText("Name"), "Wind down");
  await fireEvent.changeText(screen.getByLabelText("Time"), "23:15");
  await fireEvent.press(screen.getByLabelText("Weekends"));
  await fireEvent.press(screen.getByLabelText("Add a step"));
  await fireEvent.press(screen.getByLabelText("Step 2 Turn off"));
  await fireEvent.changeText(screen.getByLabelText("Step 2 at a later time"), "00:00");
  await fireEvent.press(screen.getByLabelText("Save"));
  expect(await screen.findByText("Saved the routine “Wind down”.")).toBeTruthy();
  expect(sent[0].body).toEqual({
    definition: {
      name: "Wind down",
      trigger: { type: "time", at: "23:15" },
      days: [5, 6],
      only_if_home: false,
      steps: [
        { device: "Floor Lamp", action: "set", brightness: 30 },
        { device: "Floor Lamp", action: "off", at: "00:00" },
      ],
    },
  });
  expect(sent[1].path).toBe("/v1/approvals/a1/decision");
  expect(sent[1].body.proof).toMatchObject({ kind: "device_key", device_id: "dev-1" });
});

test("a shared routine goes to Approvals and this phone signs nothing", async () => {
  await open("/routines", false);
  await fireEvent.press(await screen.findByLabelText("Edit Wind down"));
  await fireEvent.press(await screen.findByLabelText("Save"));
  expect(await screen.findByText(/Sent to Approvals/)).toBeTruthy();
  expect(sent).toHaveLength(1);
  expect(sent[0].body.routine_id).toBe("r1");
});

test("run now and delete call their routes", async () => {
  await open("/routines");
  await fireEvent.press(await screen.findByLabelText("Edit Wind down"));
  await fireEvent.press(await screen.findByLabelText("Run now"));
  await waitFor(() => expect(sent.at(-1)?.path).toBe("/v1/home/routines/r1/run"));
  expect(await screen.findByText("Ran it. (demo data)")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Delete routine"));
  await waitFor(() => expect(sent.at(-1)?.path).toBe("/v1/home/routines/r1"));
});

test("days picked one by one stay open, and a minus sign can be typed", async () => {
  await open("/routines", true, []);
  await fireEvent.press(await screen.findByLabelText("New routine"));
  await fireEvent.press(await screen.findByLabelText("Pick days"));
  for (const day of ["Tue", "Wed", "Thu", "Fri", "Sat"]) await fireEvent.press(screen.getByLabelText(day));
  expect(screen.getByLabelText("Sat").props.accessibilityState.selected).toBe(true);

  await fireEvent.press(screen.getByLabelText("Sunrise or sunset"));
  const offset = () => screen.getByLabelText("Minutes after (negative is before)");
  await fireEvent.changeText(offset(), "-");
  expect(offset().props.value).toBe("-");
  await fireEvent.changeText(offset(), "-30");
  expect(offset().props.value).toBe("-30");
});

const card: S["RoutineCard"] = { kind: "routine", approval_id: "a9", routine_id: "r9", mine: true, approver: "Arnav", summary: "Routine for Arnav: “Night”, every day at 23:00: Floor Lamp off.", expires_at: "2999-12-22T22:00:00Z", definition: { name: "Night", trigger: { type: "time", at: "23:00", offset_minutes: 0, minutes_before: 0 }, days: "every", steps: [{ device: "Floor Lamp", action: "off" }], only_if_home: false } };
const reply = () =>
  sse(
    'event: notice\ndata: {"text": "The approval for “x” expired."}\n\n',
    'event: text\ndata: {"text": "Here it is."}\n\n',
    `event: card\ndata: ${JSON.stringify(card)}\n\n`,
    `event: done\ndata: ${JSON.stringify({ turn_id: "t", conversation_id: "c1", data_class: "public", demo: false, status: "ok", cut_off: false })}\n\n`,
  );

async function askInChat() {
  await open("/chat", true, [], { "POST /v1/chat": reply });
  await fireEvent.changeText(await screen.findByLabelText("Message"), "every night");
  await fireEvent.press(screen.getByLabelText("Send"));
  await screen.findByText(card.summary);
}

test("a routine asked for in chat is a card, and Save signs it with this phone's key", async () => {
  await askInChat();
  expect(screen.getByText("The approval for “x” expired.")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Save"));
  expect(await screen.findByText("Saved the routine “Wind down”.")).toBeTruthy();
  expect(sent.map((x) => x.path)).toEqual(["/v1/approvals/a9/decision"]);
  expect(sent[0].body.proof).toMatchObject({ kind: "device_key", device_id: "dev-1" });
});

test("Edit on the card opens the editor filled in, with nothing to run or delete", async () => {
  await askInChat();
  await fireEvent.press(screen.getByLabelText("Edit"));
  expect((await screen.findByLabelText("Name")).props.value).toBe("Night");
  expect(screen.queryByLabelText("Delete routine")).toBeNull();
  await fireEvent.press(screen.getByLabelText("Save"));
  // the editor leaves out the zero offsets; core fills them in
  const definition = { ...card.definition, trigger: { type: "time", at: "23:00" } };
  await waitFor(() => expect(sent[0]).toEqual({ path: "/v1/home/routines", body: { routine_id: "r9", definition } }));
});

test.each(["rejected", "expired"])("a card that was %s does not say it saved", async (status) => {
  await open("/chat", true, [], { "POST /v1/chat": reply, "POST /v1/approvals/:id/decision": () => json({ ran: false, approval: decided({ status }) }) });
  await fireEvent.changeText(await screen.findByLabelText("Message"), "every night");
  await fireEvent.press(screen.getByLabelText("Send"));
  await fireEvent.press(await screen.findByLabelText("Save"));
  expect(await screen.findByText("This was replaced or has expired.")).toBeTruthy();
  expect(screen.queryByText("Saved.")).toBeNull();
  expect(screen.queryByLabelText("Save")).toBeNull();
});

test("a lapsed card's edit is asked for afresh", async () => {
  let posts = 0;
  const post = () => {
    posts++;
    return posts === 1 ? refusal("No such routine", 404) : json({ approval_id: "a1", own: false, expires_at: "2999-01-01T00:00:00Z" } satisfies S["RoutineAsked"], 201);
  };
  await open("/chat", true, [], { "POST /v1/chat": reply, "POST /v1/home/routines": post });
  await fireEvent.changeText(await screen.findByLabelText("Message"), "every night");
  await fireEvent.press(screen.getByLabelText("Send"));
  await fireEvent.press(await screen.findByLabelText("Edit"));
  await screen.findByLabelText("Name");
  await fireEvent.press(screen.getByLabelText("Save"));
  await waitFor(() => expect(posts).toBe(2));
});

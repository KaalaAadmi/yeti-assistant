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

const item = (id: string, name: string, group: string, more: Partial<S["WardrobeItem"]> = {}): S["WardrobeItem"] => ({
  id, name, group, category: group, subtype: "tee", colour: "Grey", season: "all year", formality: "casual",
  status: "active", source: "album", uncertain: [], possible_same_as: null, cutout: "ok", ...more,
});
const ITEMS = [item("L-001", "Navy overshirt", "layers"), item("T-002", "Grey tee", "tops"), item("L-004", "Green shell", "layers", { status: "pending", possible_same_as: "L-001", uncertain: ["colour"] })];
const one = (suggestion_id: number, items = ITEMS.slice(0, 2)): S["SetOutfit"] => ({ suggestion_id, rank: 1, name: "Outfit 1", why: "Easy.", items, collage: "s1-1.png", worn: false });
const outfit: S["OutfitSet"] = { set_id: 1, title: "Today · office", outfits: [one(11)], text: "1.", demo: true };
const none: S["OutfitSet"] = { ...outfit, set_id: 2, outfits: [], text: "Nothing new left to suggest." };
const suggest: S["Suggest"] = { office_days: true, before_events: true, every_morning: false };
const check: Omit<S["VerdictCard"], "kind"> = { id: 7, name: "Green shell jacket", verdict: "skip", reason: "You have one.", text: "Skip.", demo: true };
const past: S["History"] = {
  outfit_sets: [{ set_id: 2, created_at: "2026-12-22T08:00:00Z", request: "dinner", source: "chat", previous_set_id: 1, outfits: [{ ...one(21), worn: true }] }],
  verdicts: [{ id: 7, created_at: "2026-12-22T08:00:00Z", url: "", note: "", product_name: "Green shell jacket", first_verdict: "skip", second_opinions: [{ requested_at: "x", verdict: "buy", agree: false, reason: "Warmer." }], decision: "bought" }],
};

let sent: { path: string; body: any }[];
let reads = 0; // GETs of the screen

async function open(url: string, role = "owner", more: Record<string, () => Response> = {}) {
  sent = [];
  await SecureStore.setItemAsync("yeti.dev-user", JSON.stringify({ role, name: "Arnav" }));
  const record = (answer: () => Response) => (u: URL, body: unknown) => {
    sent.push({ path: u.pathname, body });
    return answer();
  };
  const core = fakeCore({
    "GET /v1/approvals": () => json([]),
    "GET /v1/discord/link-requests": () => json([]),
    "GET /v1/conversations": () => json([]),
    "GET /v1/wardrobe": () => {
      reads += 1;
      return json({ items: ITEMS, suggest, demo: true } satisfies S["WardrobeOut"]);
    },
    "GET /v1/wardrobe/history": () => json(past),
    "POST /v1/wardrobe/sync": record(() => json({ text: "Synced. Nothing new." } satisfies S["Synced"])),
    "POST /v1/wardrobe/outfits": record(() => json(outfit)),
    "POST /v1/wardrobe/outfits/1/another": record(() => json(none)),
    "PATCH /v1/wardrobe/items/:id": record(() => json(ITEMS[1])),
    "POST /v1/wardrobe/items/:id/resolve": record(() => json(ITEMS[1])),
    "POST /v1/wardrobe/worn": record(() => new Response(null, { status: 204 })),
    "PATCH /v1/wardrobe/settings": record(() => json({ ...suggest, every_morning: true } satisfies S["Suggest"])),
    "POST /v1/wardrobe/buy-checks/7/second-opinion": record(() => json({ requested_at: "x", verdict: "buy", agree: false, reason: "Warmer." } satisfies S["Opinion"])),
    "POST /v1/wardrobe/buy-checks/7/decision": record(() => new Response(null, { status: 204 })),
    "GET /v1/today": () => json({ brief: null, leave_by: null, office_week: { week_start: "2026-12-21", done: 0, target: 3, days: [] }, reminders: [], shopping_open: 0, outfit } satisfies S["TodayOut"]),
    "POST /v1/chat": () =>
      sse(
        `event: card\ndata: ${JSON.stringify({ kind: "outfit", ...outfit })}\n\n`,
        `event: card\ndata: ${JSON.stringify({ kind: "verdict", ...check })}\n\n`,
        `event: done\ndata: ${JSON.stringify({ turn_id: "t", conversation_id: "c", data_class: "private", demo: true, status: "ok", cut_off: false })}\n\n`,
      ),
    ...more,
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
  return core;
}

test("the screen says how to add clothes, offers no camera, and asks for no outfit by itself", async () => {
  await open("/wardrobe");
  expect(await screen.findByText(/add it to “Clothes” in Immich/)).toBeTruthy();
  expect(screen.queryByLabelText("Take a photo")).toBeNull();
  expect(screen.queryByLabelText("Choose a photo")).toBeNull();
  expect(sent).toEqual([]);
});

test("a cut-out made after the reply is read again shortly after", async () => {
  await open("/wardrobe");
  await screen.findByText("Not sure of: colour.");
  jest.useFakeTimers();
  await fireEvent.press(screen.getByLabelText("Cut out again"));
  await waitFor(() => expect(reads).toBeGreaterThan(1));
  const before = reads;
  await jest.advanceTimersByTimeAsync(20_000);
  await waitFor(() => expect(reads).toBe(before + 1));
  jest.useRealTimers();
});

test("new from Immich: accept, same as, cut-out choices", async () => {
  await open("/wardrobe");
  expect(await screen.findByText("Not sure of: colour.")).toBeTruthy();
  expect(screen.getByLabelText("Green shell").props.source.uri).toContain("/v1/wardrobe/items/L-004/photo");
  await fireEvent.press(screen.getByLabelText("Use the photo instead"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/items/L-004", body: { cutout: "use_crop" } }));
  await fireEvent.press(screen.getByLabelText("Cut out again"));
  await waitFor(() => expect(sent.at(-1)!.body).toEqual({ cutout: "redo" }));
  await fireEvent.press(screen.getByLabelText("Same as…"));
  await fireEvent.press(screen.getByLabelText("Same as Navy overshirt"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/items/L-004/resolve", body: { action: "same", target: "L-001" } }));
});

test("only the corrected tag is sent; in the wash; sync", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByLabelText("Edit Grey tee"));
  await fireEvent.changeText(screen.getByLabelText("Season"), "summer");
  await fireEvent.press(screen.getByLabelText("Save tags"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/items/T-002", body: { overrides: { season: "summer" } } }));
  await fireEvent.press(await screen.findByLabelText("Edit Grey tee"));
  await fireEvent.press(screen.getByLabelText("In the wash"));
  await waitFor(() => expect(sent.at(-1)!.body).toEqual({ status: "out" }));
  await fireEvent.press(await screen.findByLabelText("Sync"));
  expect(await screen.findByText("Synced. Nothing new.")).toBeTruthy();
});

test("an outfit: collage, wore this, another set in place, and when nothing is left", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByText("Outfits"));
  await fireEvent.press(screen.getByLabelText("Suggest an outfit"));
  const collage = await screen.findByLabelText("Collage: Navy overshirt, Grey tee");
  expect(collage.props.source).toEqual({ uri: expect.stringContaining("/v1/wardrobe/collages/s1-1.png"), headers: { "X-Dev-User": "owner" } });
  await fireEvent.press(screen.getByLabelText("Wore this"));
  expect(await screen.findByText("Noted.")).toBeTruthy();
  expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/worn", body: { suggestion_id: 11 } });
  await fireEvent.press(screen.getByLabelText("Another set"));
  expect(await screen.findByText("Nothing new left to suggest.")).toBeTruthy();
  expect(screen.queryByLabelText("Another set")).toBeNull();
  expect(screen.getByLabelText("Collage: Navy overshirt, Grey tee")).toBeTruthy(); // still there
  expect(screen.getByLabelText("Worn")).toBeDisabled();
  await fireEvent(screen.getByLabelText("Every morning"), "valueChange", true);
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/settings", body: { every_morning: true } }));
});

test("history has the chain with the one worn, and the verdicts", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByText("History"));
  expect(screen.getByText(/set 2, after set 1/i)).toBeTruthy();
  expect(screen.getByText("Worn: Navy overshirt, Grey tee")).toBeTruthy();
  await fireEvent.press(screen.getByText("Verdicts"));
  expect(screen.getByText("Skip: Green shell jacket")).toBeTruthy();
  expect(screen.getByText("Second opinion: Buy, disagrees. Warmer.")).toBeTruthy();
});

test("a second opinion is asked only by its button, which says what it sends", async () => {
  await open("/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "buy this?");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByText("Sends your profile and these photos to a cloud model.")).toBeTruthy();
  expect(screen.getByLabelText("Outfit")).toBeTruthy();
  expect(sent).toEqual([]);
  await fireEvent.press(screen.getByLabelText("Second opinion"));
  expect(await screen.findByText("Second opinion: Buy, disagrees. Warmer.")).toBeTruthy();
  await fireEvent.press(screen.getByLabelText("Skipped"));
  expect(await screen.findByText("Noted: skipped.")).toBeTruthy();
  expect(screen.queryByLabelText("Bought")).toBeNull();
  expect(screen.queryByLabelText("Skipped")).toBeNull();
  expect(sent.map((s) => s.path)).toEqual(["/v1/wardrobe/buy-checks/7/second-opinion", "/v1/wardrobe/buy-checks/7/decision"]);
});

test("Today shows the outfit core offers", async () => {
  await open("/today");
  expect(await screen.findByLabelText("Collage: Navy overshirt, Grey tee")).toBeTruthy();
});

test("anyone but the owner is sent away and asks core for nothing", async () => {
  const core = await open("/wardrobe", "flatmate");
  await waitFor(() => expect(screen).toHavePathname("/chat"));
  expect(core.calls.filter((c) => c.path.startsWith("/v1/wardrobe"))).toEqual([]);
});

test("More shows Wardrobe to the owner only", async () => {
  await open("/more");
  expect(await screen.findByLabelText("Wardrobe")).toBeTruthy();
});

test("More hides Wardrobe from a flatmate", async () => {
  await open("/more", "flatmate");
  expect(await screen.findByLabelText("Lists")).toBeTruthy();
  expect(screen.queryByLabelText("Wardrobe")).toBeNull();
});

test("a check too old for a second opinion says what to do", async () => {
  await open("/chat", "owner", {
    "POST /v1/wardrobe/buy-checks/7/second-opinion": () => refusal("Run the buy check again.", 400),
  });
  await fireEvent.changeText(await screen.findByLabelText("Message"), "should I buy this?");
  await fireEvent.press(screen.getByLabelText("Send"));
  await fireEvent.press(await screen.findByLabelText("Second opinion"));
  expect(await screen.findByText("Run the buy check again.")).toBeTruthy();
});

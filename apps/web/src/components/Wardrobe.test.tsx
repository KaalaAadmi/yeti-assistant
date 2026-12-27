import type { Body } from "@yeti/api-client";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Chat } from "./Chat";
import { Outfit, Verdict } from "./Outfit";
import { TodayScreen } from "./Today";
import { Wardrobe } from "./Wardrobe";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("./Requests", () => ({ Requests: () => null }));
vi.mock("@/api/events", () => ({ watchEvents: () => () => {} }));

const item = (id: string, name: string, group: string, more: Partial<S["WardrobeItem"]> = {}): S["WardrobeItem"] => ({
  id, name, group, category: group, subtype: "tee", colour: name.split(" ")[0], season: "all year", formality: "casual",
  status: "active", source: "album", uncertain: [], possible_same_as: null, cutout: "ok", ...more,
});
const ITEMS = [item("L-001", "Navy overshirt", "layers"), item("T-002", "Grey tee", "tops"), item("L-004", "Green shell", "layers", { status: "pending", possible_same_as: "L-001", uncertain: ["colour"] })];
const one = (suggestion_id: number, items = ITEMS.slice(0, 2)): S["SetOutfit"] => ({ suggestion_id, rank: 1, name: "Outfit 1", why: "Easy.", items, collage: "s1-1.png", worn: false });
const outfit: S["OutfitSet"] = { set_id: 1, title: "Today · office", outfits: [one(11)], text: "1. Navy overshirt, Grey tee", demo: true };
const other: S["OutfitSet"] = { ...outfit, set_id: 2, outfits: [one(21, [ITEMS[1]])] };
const none: S["OutfitSet"] = { ...outfit, set_id: 3, outfits: [], text: "Nothing new left to suggest." };
const suggest: S["Suggest"] = { office_days: true, before_events: true, every_morning: false };
const check: Omit<S["VerdictCard"], "kind"> = { id: 7, name: "Green shell jacket", verdict: "skip", reason: "You have one.", text: "Skip.", demo: true };
const past: S["History"] = {
  outfit_sets: [{ set_id: 2, created_at: "2026-12-22T08:00:00Z", request: "dinner", source: "chat", previous_set_id: 1, outfits: [{ ...one(21), worn: true }] }],
  verdicts: [{ id: 7, created_at: "2026-12-22T08:00:00Z", url: "", note: "", product_name: "Green shell jacket", first_verdict: "skip", second_opinions: [{ requested_at: "x", verdict: "buy", agree: false, reason: "Warmer." }], decision: "bought" }],
};

let sent: { method: string; path: string; body: any }[];
let reads = 0; // GETs of the screen
const json = (body: Body, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  sent = [];
  URL.createObjectURL = () => "blob:photo";
  URL.revokeObjectURL = () => {};
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const url = new URL(request.url);
    const path = url.pathname;
    const text = await request.text();
    if (request.method !== "GET") sent.push({ method: request.method, path, body: text ? JSON.parse(text) : null });
    if (path.endsWith("/photo") || path.includes("/collages/")) return new Response("png", { headers: { "Content-Type": "image/png" } });
    if (path === "/v1/wardrobe") reads += 1;
    if (path === "/v1/wardrobe") return json({ items: ITEMS, suggest, demo: true } satisfies S["WardrobeOut"]);
    if (path === "/v1/wardrobe/history") return json(past);
    if (path === "/v1/wardrobe/sync") return json({ text: "Synced. Nothing new." });
    if (path === "/v1/wardrobe/outfits") return json(outfit);
    if (path === "/v1/wardrobe/outfits/1/another") return json(other);
    if (path === "/v1/wardrobe/outfits/2/another") return json(none);
    if (path === "/v1/wardrobe/worn" || path.endsWith("/decision")) return json(null, 204);
    if (path.endsWith("/second-opinion")) return json({ requested_at: "x", verdict: "buy", agree: false, reason: "Warmer." });
    if (path === "/v1/wardrobe/settings") return json({ ...suggest, every_morning: true });
    if (path === "/v1/today") return json({ brief: null, leave_by: null, office_week: { week_start: "2026-12-21", done: 0, target: 3, days: [] }, reminders: [], shopping_open: 0, outfit } satisfies S["TodayOut"]);
    if (path === "/v1/conversations") return json([]);
    if (path === "/v1/chat")
      return new Response(`event: card\ndata: ${JSON.stringify({ kind: "outfit", ...outfit } satisfies S["OutfitCard"])}\n\nevent: card\ndata: ${JSON.stringify({ kind: "verdict", ...check } satisfies S["VerdictCard"])}\n\nevent: done\ndata: ${JSON.stringify({ turn_id: "t", conversation_id: "c", data_class: "private", demo: true, status: "ok", cut_off: false, spoken: null, sources: [] } satisfies S["ChatDone"])}\n\n`);
    return json(path.startsWith("/v1/wardrobe/items") ? ITEMS[0] : {});
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { id: "1", name: "Arnav", role: "owner" } as never;

test("the card shows the collage, takes 'wore this', and moves to another set in place", async () => {
  render(<Outfit role="owner" outfit={outfit} />);
  const card = screen.getByRole("article", { name: "Outfit" });
  expect(await within(card).findByRole("img", { name: "Collage: Navy overshirt, Grey tee" })).toHaveAttribute("src", "blob:photo");
  await userEvent.click(within(card).getByRole("button", { name: "Wore this" }));
  expect(await within(card).findByText("Noted.")).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "Worn" })).toBeDisabled(); // one wear, one tap
  expect(sent).toEqual([{ method: "POST", path: "/v1/wardrobe/worn", body: { suggestion_id: 11 } }]);
  await userEvent.click(within(card).getByRole("button", { name: "Another set" }));
  expect(await within(card).findByRole("img", { name: "Collage: Grey tee" })).toBeInTheDocument();
  await userEvent.click(within(card).getByRole("button", { name: "Another set" }));
  expect(await within(card).findByText("Nothing new left to suggest.")).toBeInTheDocument();
  expect(within(card).getByRole("img", { name: "Collage: Grey tee" })).toBeInTheDocument(); // still there to wear
  expect(within(card).queryByRole("button", { name: "Another set" })).not.toBeInTheDocument();
});

test("a second opinion is asked only by its button, which says what it sends", async () => {
  render(<Verdict role="owner" check={check} />);
  expect(screen.getByText("Sends your profile and these photos to a cloud model.")).toBeInTheDocument();
  expect(sent).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: "Second opinion" }));
  expect(await screen.findByText("disagrees")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Skipped" }));
  expect(await screen.findByText("Noted: skipped.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^(Bought|Skipped)$/ })).not.toBeInTheDocument();
  expect(sent.map((s) => s.path)).toEqual(["/v1/wardrobe/buy-checks/7/second-opinion", "/v1/wardrobe/buy-checks/7/decision"]);
});

test("a cut-out made after the reply is read again shortly after", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  render(<Wardrobe me={me} />);
  const fresh = await screen.findByRole("region", { name: "New from Immich" });
  fireEvent.click(within(fresh).getByRole("button", { name: "Cut out again" }));
  await waitFor(() => expect(reads).toBeGreaterThan(1));
  const before = reads;
  await vi.advanceTimersByTimeAsync(20_000);
  await waitFor(() => expect(reads).toBe(before + 1));
  vi.useRealTimers();
});

test("new from Immich is accepted, matched, cut out again", async () => {
  render(<Wardrobe me={me} />);
  const fresh = await screen.findByRole("region", { name: "New from Immich" });
  expect(within(fresh).getByText("Not sure of: colour.")).toBeInTheDocument();
  await userEvent.click(within(fresh).getByRole("button", { name: "Use the photo instead" }));
  await waitFor(() => expect(sent.at(-1)).toEqual({ method: "PATCH", path: "/v1/wardrobe/items/L-004", body: { cutout: "use_crop" } }));
  await userEvent.click(within(fresh).getByRole("button", { name: "Cut out again" }));
  await waitFor(() => expect(sent.at(-1)!.body).toEqual({ cutout: "redo" }));
  await userEvent.click(within(fresh).getByRole("button", { name: "Same item" }));
  await waitFor(() => expect(sent.at(-1)).toEqual({ method: "POST", path: "/v1/wardrobe/items/L-004/resolve", body: { action: "same", target: "L-001" } }));
});

test("only the corrected tag is sent; in the wash; sync; the add hint; no file input", async () => {
  const { container } = render(<Wardrobe me={me} />);
  await userEvent.click(await screen.findByRole("button", { name: "Edit Grey tee" }));
  const form = screen.getByRole("form", { name: "Grey tee" });
  fireEvent.change(within(form).getByLabelText("Season"), { target: { value: "summer" } });
  await userEvent.click(within(form).getByRole("button", { name: "Save tags" }));
  await waitFor(() => expect(sent.at(-1)).toEqual({ method: "PATCH", path: "/v1/wardrobe/items/T-002", body: { overrides: { season: "summer" } } }));
  await userEvent.click(await screen.findByRole("button", { name: "Edit Grey tee" }));
  await userEvent.click(screen.getByRole("button", { name: "In the wash" }));
  await waitFor(() => expect(sent.at(-1)!.body).toEqual({ status: "out" }));
  await userEvent.click(screen.getByRole("button", { name: "Sync" }));
  expect(await screen.findByText("Synced. Nothing new.")).toBeInTheDocument();
  expect(screen.getByText(/add it to “Clothes” in Immich/)).toBeInTheDocument();
  expect(container.querySelector('input[type="file"]')).toBeNull();
});

test("history has the outfit chain with the one worn, and the verdicts", async () => {
  render(<Wardrobe me={me} />);
  const history = await screen.findByRole("region", { name: "History" });
  expect(await within(history).findByText(/set 2, after set 1/)).toBeInTheDocument();
  expect(within(history).getByText("Worn")).toBeInTheDocument();
  await userEvent.click(within(history).getByRole("tab", { name: "Verdicts" }));
  expect(within(history).getByText(/bought/)).toBeInTheDocument();
  expect(within(history).getByText("disagrees")).toBeInTheDocument();
});

test("the screen asks for an outfit only when told to", async () => {
  render(<Wardrobe me={me} />);
  await screen.findByRole("list", { name: "Items" });
  expect(sent).toEqual([]);
  await userEvent.click(screen.getByRole("button", { name: "Suggest" }));
  expect(await screen.findByRole("article", { name: "Outfit" })).toBeInTheDocument();
});

test("Today and Chat show the cards", async () => {
  render(<TodayScreen me={me} />);
  expect(await screen.findByRole("article", { name: "Outfit" })).toHaveTextContent("Today · office");
  cleanup();
  render(<Chat me={me} />);
  await userEvent.type(await screen.findByLabelText("Message"), "what should I wear");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByRole("article", { name: "Verdict" })).toHaveTextContent("You have one.");
  expect(screen.getByRole("article", { name: "Outfit" })).toHaveTextContent("Grey tee");
});

test("a check too old for a second opinion says what to do", async () => {
  vi.stubGlobal("fetch", async () => json({ detail: "Run the buy check again." }, 400));
  render(<Verdict role="owner" check={check} />);
  await userEvent.click(screen.getByRole("button", { name: "Second opinion" }));
  expect(await screen.findByText("Run the buy check again.")).toBeInTheDocument();
});

test("an item the Engine gave no season can still have its colour corrected", async () => {
  ITEMS[1] = { ...ITEMS[1], season: "" };
  render(<Wardrobe me={me} />);
  await userEvent.click(await screen.findByRole("button", { name: "Edit Grey tee" }));
  const colour = screen.getByLabelText("Colour");
  await userEvent.clear(colour);
  await userEvent.type(colour, "Charcoal");
  await userEvent.click(screen.getByRole("button", { name: "Save tags" }));
  await waitFor(() => expect(sent.at(-1)!.body).toEqual({ overrides: { colour: "Charcoal" } }));
});

test("away from Tailscale an outfit and a verdict offer no action core would refuse", () => {
  render(
    <>
      <Outfit role="owner" outfit={outfit} away />
      <Verdict role="owner" check={check} away />
    </>,
  );
  expect(screen.queryByRole("button")).not.toBeInTheDocument();
  expect(screen.getAllByText("Turn on Tailscale to open this")).toHaveLength(2);
});

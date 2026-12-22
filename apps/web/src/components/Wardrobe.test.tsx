import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Chat } from "./Chat";
import { Outfit } from "./Outfit";
import { TodayScreen } from "./Today";
import { Wardrobe } from "./Wardrobe";

vi.mock("./Requests", () => ({ Requests: () => null }));
vi.mock("@/api/events", () => ({ watchEvents: () => () => {} }));

const item = (id: string, name: string, group: string) => ({ id, name, group, kind: name.split(" ")[1], colour: name.split(" ")[0], season: "all year", formality: "casual" });
const ITEMS = [item("w1", "Navy overshirt", "layers"), item("w4", "Grey tee", "tops")];
const outfit = { title: "Today · office", items: ITEMS, why: "Rain about, so take the layer.", demo: true };
const other = { ...outfit, items: [ITEMS[1]], why: "Lighter." };
const tags = { kind: "jeans", colour: "blue", season: "all year", formality: "casual" };
const suggest = { office_days: true, before_events: true, every_morning: false };

let sent: { method: string; path: string; body: any }[];
let fails: boolean;
const json = (body: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  sent = [];
  fails = false;
  URL.createObjectURL = () => "blob:photo";
  URL.revokeObjectURL = () => {};
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const url = new URL(request.url);
    const path = url.pathname;
    const text = await request.text();
    if (request.method !== "GET") sent.push({ method: request.method, path, body: text ? JSON.parse(text) : null });
    if (path.endsWith("/photo")) return new Response("png", { headers: { "Content-Type": "image/png" } });
    if (path === "/v1/wardrobe") return json({ items: ITEMS, outfit: url.searchParams.get("option") === "1" ? other : outfit, verdicts: [{ buy: false, why: "You already have 1 blue jeans." }], suggest, demo: true });
    if (path === "/v1/wardrobe/tags") return fails ? json({ detail: "I can't tag photos here: that needs a model that runs at home, and none is set up." }, 503) : json(tags);
    if (path === "/v1/wardrobe/worn") return json(null, 204);
    if (path === "/v1/wardrobe/settings") return json({ ...suggest, every_morning: true });
    if (path === "/v1/wardrobe/verdicts") return json({ buy: true, why: "Nothing like it yet." }, 201);
    if (path === "/v1/today") return json({ brief: null, leave_by: null, office_week: { done: 0, target: 3, days: [] }, reminders: [], shopping_open: 0, outfit });
    if (path === "/v1/conversations") return json([]);
    if (path === "/v1/chat")
      return new Response(`event: card\ndata: ${JSON.stringify({ kind: "outfit", ...outfit })}\n\nevent: done\ndata: ${JSON.stringify({ turn_id: "t", conversation_id: "c", data_class: "personal", demo: true, status: "ok", cut_off: false })}\n\n`);
    return json(path.startsWith("/v1/wardrobe/items") ? { ...ITEMS[0], ...tags } : {}, request.method === "POST" ? 201 : 200);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { id: "1", name: "Arnav", role: "owner" } as never;
const photo = () => new File([new Uint8Array([137, 80, 78, 71])], "shirt.png", { type: "image/png" });

test("shows the outfit with its photos, takes 'wore this' and offers another", async () => {
  render(<Wardrobe me={me} />);
  const today = await screen.findByRole("article", { name: "Outfit" });
  expect(within(today).getByText("Today · office")).toBeInTheDocument();
  expect(await within(today).findByRole("img", { name: "Navy overshirt" })).toHaveAttribute("src", "blob:photo");
  expect(within(today).getByText("(demo data)")).toBeInTheDocument();
  await userEvent.click(within(today).getByRole("button", { name: "Wore this" }));
  expect(await within(today).findByText("Noted.")).toBeInTheDocument();
  expect(sent).toEqual([{ method: "POST", path: "/v1/wardrobe/worn", body: { item_ids: ["w1", "w4"] } }]);
  await userEvent.click(within(today).getByRole("button", { name: "Another option" }));
  expect(await within(today).findByText("Lighter.")).toBeInTheDocument();
});

test("filters the items and switches when to suggest", async () => {
  render(<Wardrobe me={me} />);
  const grid = await screen.findByRole("list", { name: "Items" });
  expect(within(grid).getAllByRole("listitem")).toHaveLength(2);
  await userEvent.click(screen.getByRole("tab", { name: "Tops" }));
  expect(within(grid).getAllByRole("listitem")).toHaveLength(1);
  await userEvent.click(screen.getByRole("switch", { name: "Every morning" }));
  await waitFor(() => expect(sent).toEqual([{ method: "PATCH", path: "/v1/wardrobe/settings", body: { every_morning: true } }]));
  expect(screen.getByRole("switch", { name: "Every morning" })).toBeChecked();
});

test("an item is tagged first and saved with the corrected tags", async () => {
  render(<Wardrobe me={me} />);
  await userEvent.upload(await screen.findByLabelText("Add an item"), photo());
  const form = await screen.findByRole("form", { name: "Add an item" });
  expect(within(form).getByLabelText("Type")).toHaveValue("jeans");
  expect(within(form).getByRole("img", { name: "The photo" })).toHaveAttribute("src", "data:image/jpeg;base64,iVBORw==");
  expect(sent.map((s) => s.path)).toEqual(["/v1/wardrobe/tags"]);
  fireEvent.change(within(form).getByLabelText("Colour"), { target: { value: "black" } });
  await userEvent.click(within(form).getByRole("button", { name: "Save to “Clothes”" }));
  await waitFor(() => expect(sent.at(-1)).toEqual({ method: "POST", path: "/v1/wardrobe/items", body: { photo: "iVBORw==", tags: { ...tags, colour: "black" } } }));
});

test("with no home model it says so and offers nothing to save", async () => {
  fails = true;
  render(<Wardrobe me={me} />);
  await userEvent.upload(await screen.findByLabelText("Add an item"), photo());
  expect(await screen.findByText(/runs at home/)).toBeInTheDocument();
  expect(screen.queryByRole("form", { name: "Add an item" })).not.toBeInTheDocument();
});

test("a tag can be corrected, and a shop photo gets a verdict", async () => {
  render(<Wardrobe me={me} />);
  await userEvent.click(await screen.findByRole("button", { name: "Edit Grey tee" }));
  const form = screen.getByRole("form", { name: "Grey tee" });
  expect(await within(form).findByRole("img", { name: "Grey tee" })).toBeInTheDocument();
  fireEvent.change(within(form).getByLabelText("Season"), { target: { value: "summer" } });
  await userEvent.click(within(form).getByRole("button", { name: "Save tags" }));
  await waitFor(() => expect(sent.at(-1)).toEqual({ method: "PATCH", path: "/v1/wardrobe/items/w4", body: { kind: "tee", colour: "Grey", season: "summer", formality: "casual" } }));
  await userEvent.upload(screen.getByLabelText("Should I buy this?"), photo());
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ path: "/v1/wardrobe/verdicts" }));
});

test("Today shows the outfit core offers", async () => {
  render(<TodayScreen me={me} />);
  const card = await screen.findByRole("article", { name: "Outfit" });
  expect(within(card).getByText("Rain about, so take the layer.")).toBeInTheDocument();
});

test("Chat shows the outfit card", async () => {
  render(<Chat me={me} />);
  await userEvent.type(await screen.findByLabelText("Message"), "what should I wear");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByRole("article", { name: "Outfit" })).toHaveTextContent("Grey tee");
});

test("a second click on Save adds the item once", async () => {
  render(<Wardrobe me={me} />);
  await userEvent.upload(await screen.findByLabelText("Add an item"), photo());
  const save = within(await screen.findByRole("form", { name: "Add an item" })).getByRole("button", { name: "Save to “Clothes”" });
  fireEvent.click(save);
  fireEvent.click(save);
  await waitFor(() => expect(screen.queryByRole("form", { name: "Add an item" })).not.toBeInTheDocument());
  expect(sent.filter((s) => s.path === "/v1/wardrobe/items")).toHaveLength(1);
});

test("a reload with the same outfit keeps the chosen option; offline says so", async () => {
  const { rerender } = render(<Outfit role="owner" outfit={outfit} />);
  await userEvent.click(screen.getByRole("button", { name: "Another option" }));
  expect(await screen.findByText("Lighter.")).toBeInTheDocument();
  rerender(<Outfit role="owner" outfit={{ ...outfit }} />);
  expect(screen.getByText("Lighter.")).toBeInTheDocument();
  vi.stubGlobal("fetch", async () => Promise.reject(new TypeError("offline")));
  await userEvent.click(screen.getByRole("button", { name: "Wore this" }));
  expect(await screen.findByText("I can't reach the server.")).toBeInTheDocument();
});

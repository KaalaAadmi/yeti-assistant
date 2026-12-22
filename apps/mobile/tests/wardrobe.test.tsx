import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import * as ImagePicker from "expo-image-picker";
import { renderRouter } from "expo-router/testing-library";
import * as SecureStore from "expo-secure-store";

import { fakeCore, json, sse } from "./fakeCore";

jest.mock("../src/live", () => ({
  LiveProvider: ({ children }: { children: React.ReactNode }) => children,
  useLive: () => ({ requests: {}, offline: false, pulse: 0 }),
}));
jest.mock("expo-image-picker", () => ({
  requestCameraPermissionsAsync: jest.fn(async () => ({ granted: true })),
  launchCameraAsync: jest.fn(async () => ({ canceled: false, assets: [{ base64: "iVBORw==" }] })),
  launchImageLibraryAsync: jest.fn(async () => ({ canceled: true, assets: null })),
}));

const item = (id: string, name: string, group: string) => ({ id, name, group, kind: "tee", colour: "Grey", season: "all year", formality: "casual" });
const ITEMS = [item("w1", "Navy overshirt", "layers"), item("w4", "Grey tee", "tops")];
const outfit = { title: "Today · office", items: ITEMS, why: "Rain about, so take the layer.", demo: true };
const tags = { kind: "jeans", colour: "blue", season: "all year", formality: "casual" };
const suggest = { office_days: true, before_events: true, every_morning: false };

let sent: { path: string; body: any }[];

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
    "GET /v1/wardrobe": () => json({ items: ITEMS, outfit, verdicts: [{ buy: false, why: "You already have 1 blue jeans." }], suggest, demo: true }),
    "POST /v1/wardrobe/tags": record(() => json(tags)),
    "POST /v1/wardrobe/items": record(() => json(ITEMS[0], 201)),
    "PATCH /v1/wardrobe/items/:id": record(() => json(ITEMS[1])),
    "POST /v1/wardrobe/worn": record(() => new Response(null, { status: 204 })),
    "PATCH /v1/wardrobe/settings": record(() => json({ ...suggest, every_morning: true })),
    "POST /v1/wardrobe/verdicts": record(() => json({ buy: true, why: "Nothing like it yet." }, 201)),
    "GET /v1/today": () => json({ brief: null, leave_by: null, office_week: { done: 0, target: 3, days: [] }, reminders: [], shopping_open: 0, outfit }),
    "POST /v1/chat": () =>
      sse(
        `event: card\ndata: ${JSON.stringify({ kind: "outfit", ...outfit })}\n\n`,
        `event: done\ndata: ${JSON.stringify({ turn_id: "t", conversation_id: "c", data_class: "personal", demo: true, status: "ok", cut_off: false })}\n\n`,
      ),
    ...more,
  });
  global.fetch = core.impl;
  await renderRouter("./app", { initialUrl: url });
  jest.useRealTimers();
  return core;
}

test("a photo is tagged first and saved with the corrected tags", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByLabelText("Take a photo"));
  expect((await screen.findByLabelText("Type")).props.value).toBe("jeans");
  expect(screen.getByLabelText("The photo").props.source.uri).toBe("data:image/jpeg;base64,iVBORw==");
  expect(sent.map((s) => s.path)).toEqual(["/v1/wardrobe/tags"]);
  await fireEvent.changeText(screen.getByLabelText("Colour"), "black");
  await fireEvent.press(screen.getByLabelText("Save to “Clothes”"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/items", body: { photo: "iVBORw==", tags: { ...tags, colour: "black" } } }));
});

test("cancelling the picker sends nothing, and a refused camera says so", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByLabelText("Choose a photo"));
  jest.mocked(ImagePicker.requestCameraPermissionsAsync).mockResolvedValueOnce({ granted: false } as never);
  await fireEvent.press(screen.getByLabelText("Take a photo"));
  expect(await screen.findByText(/needs the camera/)).toBeTruthy();
  expect(sent).toEqual([]);
});

test("with no home model it says so and offers nothing to save", async () => {
  await open("/wardrobe", "owner", { "POST /v1/wardrobe/tags": () => json({ detail: "that needs a model that runs at home" }, 503) });
  await fireEvent.press(await screen.findByLabelText("Take a photo"));
  expect(await screen.findByText(/runs at home/)).toBeTruthy();
  expect(screen.queryByLabelText("Save to “Clothes”")).toBeNull();
});

test("a tag is corrected", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByLabelText("Edit Grey tee"));
  expect(screen.getByLabelText("Grey tee").props.source.uri).toContain("/v1/wardrobe/items/w4/photo");
  await fireEvent.changeText(screen.getByLabelText("Season"), "summer");
  await fireEvent.press(screen.getByLabelText("Save tags"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/items/w4", body: { kind: "tee", colour: "Grey", season: "summer", formality: "casual" } }));
});

test("the outfit is marked worn, and when to suggest is switched", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByText("Outfits"));
  await fireEvent.press(screen.getByLabelText("Wore this"));
  expect(await screen.findByText("Noted.")).toBeTruthy();
  expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/worn", body: { item_ids: ["w1", "w4"] } });
  await fireEvent(screen.getByLabelText("Every morning"), "valueChange", true);
  await waitFor(() => expect(sent.at(-1)).toEqual({ path: "/v1/wardrobe/settings", body: { every_morning: true } }));
});

test("verdicts are listed", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByText("Verdicts"));
  expect(screen.getByText("You already have 1 blue jeans.")).toBeTruthy();
});

test("a photo carries the sign-in", async () => {
  await open("/wardrobe");
  const photo = await screen.findByLabelText("Grey tee");
  expect(photo.props.source.headers).toEqual({ "X-Dev-User": "owner" });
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

test("Today shows the outfit core offers", async () => {
  await open("/today");
  expect(await screen.findByText("Rain about, so take the layer.")).toBeTruthy();
});

test("Chat shows the outfit card", async () => {
  await open("/chat");
  await fireEvent.changeText(await screen.findByLabelText("Message"), "what should I wear");
  await fireEvent.press(screen.getByLabelText("Send"));
  expect(await screen.findByLabelText("Outfit")).toBeTruthy();
});

test("a second tap on Save adds the item once", async () => {
  await open("/wardrobe");
  await fireEvent.press(await screen.findByLabelText("Take a photo"));
  const save = await screen.findByLabelText("Save to “Clothes”");
  void fireEvent.press(save);
  await fireEvent.press(save);
  await waitFor(() => expect(screen.queryByLabelText("Save to “Clothes”")).toBeNull());
  expect(sent.filter((s) => s.path === "/v1/wardrobe/items")).toHaveLength(1);
});

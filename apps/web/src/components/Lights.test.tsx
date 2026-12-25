import type { Body } from "@yeti/api-client";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Lights } from "./Lights";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const lamp: S["DeviceOut"] = { name: "Bedroom Lamp", domain: "light", state: "on", area: "Arnav's Bedroom", brightness: 30 };
const hall: S["DeviceOut"] = { name: "Hall Light", domain: "light", state: "off", area: "Hall", brightness: null };
const ROOMS: S["RoomOut"][] = [
  { id: "b", ha_area_id: "b", name: "Arnav's Bedroom", private_to: "u1", access: [], devices: [lamp, { ...lamp, name: "Fan Plug", domain: "switch" }] },
  { id: "h", ha_area_id: "h", name: "Hall", private_to: null, access: [], devices: [hall] },
];

let sent: Record<string, unknown>[];
let answer: () => Response;
const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  sent = [];
  answer = () => json({ text: "Set Bedroom Lamp (demo data)", fake: true, waiting_approval: false } satisfies S["HomeActionOut"]);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    if (request.url.endsWith("/v1/home/rooms")) return json(ROOMS);
    if (request.url.endsWith("/v1/home/routines")) return json({ routines: [], waiting: [] });
    sent.push(await request.json());
    return answer();
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = () => render(<Lights me={{ role: "owner", name: "Arnav" }} />);

test("it shows each light core returns, and no plug", async () => {
  show();
  expect(await screen.findByRole("heading", { name: "Bedroom Lamp" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Hall Light" })).toBeInTheDocument();
  expect(screen.queryByText("Fan Plug")).not.toBeInTheDocument();
  expect(screen.getByText("Arnav's Bedroom · private")).toBeInTheDocument();
});

test("a swatch, the brightness slider, the white slider and the switch each send one action", async () => {
  show();
  const card = await screen.findByRole("region", { name: "Bedroom Lamp" });
  const inCard = (role: string, name: string | RegExp) => within(card).getByRole(role, { name });
  await userEvent.click(inCard("button", "Pink"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Bedroom Lamp", color: "deeppink" }));
  expect(inCard("button", "Pink")).toHaveAttribute("aria-pressed", "true");

  const brightness = inCard("slider", "Brightness");
  expect(brightness).toHaveValue("30");
  fireEvent.change(brightness, { target: { value: "70" } });
  await new Promise((done) => setTimeout(done, 50)); // time for a request, if one had been made
  expect(sent).toHaveLength(1); // nothing is sent while the thumb is moving
  fireEvent.pointerUp(brightness);
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Bedroom Lamp", brightness: 70 }));

  await userEvent.click(inCard("tab", "White"));
  const warmth = inCard("slider", "Warm to cool");
  fireEvent.change(warmth, { target: { value: "4000" } });
  fireEvent.keyUp(warmth, { key: "ArrowRight" });
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Bedroom Lamp", temperature: 4000 }));

  await userEvent.click(inCard("button", "Night light"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "light_set", name: "Bedroom Lamp", temperature: 2500, brightness: 5 }));

  await userEvent.click(inCard("button", "Turn off Bedroom Lamp"));
  await waitFor(() => expect(sent.at(-1)).toEqual({ action: "turn_off", name: "Bedroom Lamp" }));
});

test("a refusal is shown in core's words", async () => {
  answer = () => json({ detail: "You don't have access to that." }, 400);
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Turn on Hall Light" }));
  expect(await screen.findByRole("status")).toHaveTextContent("You don't have access to that.");
});

test("tabbing onto a slider sends nothing", async () => {
  show();
  const card = await screen.findByRole("region", { name: "Bedroom Lamp" });
  fireEvent.keyUp(within(card).getByRole("slider", { name: "Brightness" }), { key: "Tab" });
  await new Promise((done) => setTimeout(done, 50));
  expect(sent).toHaveLength(0);
});

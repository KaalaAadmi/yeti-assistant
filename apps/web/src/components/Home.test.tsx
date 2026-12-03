import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Home } from "./Home";

const ROOMS = [
  {
    id: "r-living",
    ha_area_id: "living_room",
    name: "Living Room",
    private_to: null,
    devices: [
      { name: "living room lights", domain: "light", state: "off", area: "Living Room" },
      { name: "movie night", domain: "scene", state: "scening", area: "Living Room" },
    ],
  },
  {
    id: "r-hall",
    ha_area_id: "hall",
    name: "Hall",
    private_to: null,
    devices: [
      { name: "hall light", domain: "light", state: "off", area: "Hall" },
      { name: "front door", domain: "lock", state: "locked", area: "Hall" },
    ],
  },
  {
    id: "r-bed",
    ha_area_id: "arnav_bedroom",
    name: "Arnav's Bedroom",
    private_to: "u-arnav",
    devices: [
      { name: "bedroom lamp", domain: "light", state: "off", area: "Arnav's Bedroom" },
    ],
  },
];

const PEOPLE = [
  { id: "u-arnav", display_name: "Arnav", role: "owner" },
  { id: "u-marco", display_name: "Marco", role: "flatmate" },
];

type Call = { url: string; method: string; body: unknown };
let calls: Call[];

async function respond(request: Request): Promise<Response> {
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  const { pathname } = new URL(request.url);
  const m = request.method;

  if (pathname === "/v1/home/rooms" && m === "GET") return json(ROOMS);
  if (pathname === "/v1/people" && m === "GET") return json(PEOPLE);
  if (pathname === "/v1/home/actions" && m === "POST") {
    return json({ text: "Turned on living room lights", fake: true });
  }
  if (pathname.startsWith("/v1/home/rooms/") && m === "PATCH") {
    return json({ id: "r-living", ha_area_id: "living_room", name: "Living Room", private_to: "u-marco" });
  }
  return json({}, 404);
}

beforeEach(() => {
  calls = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const text = await request.clone().text();
    calls.push({
      url: new URL(request.url).pathname,
      method: request.method,
      body: text ? JSON.parse(text) : undefined,
    });
    return respond(request);
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Home component", () => {
  it("renders rooms and devices with actions", async () => {
    const me = { id: "u-arnav", name: "Arnav", role: "owner" };
    render(<Home me={me} />);

    expect(await screen.findByText("Living Room")).toBeInTheDocument();
    expect(screen.getByText("living room lights")).toBeInTheDocument();
    expect(screen.getByText("movie night")).toBeInTheDocument();
    expect(screen.getByText("front door")).toBeInTheDocument();

    // Turn on living room lights
    const onBtn = screen.getByRole("button", { name: "Turn on living room lights" });
    await userEvent.click(onBtn);

    await waitFor(() => {
      const actionCall = calls.find((c) => c.url === "/v1/home/actions");
      expect(actionCall).toBeDefined();
      expect(actionCall?.body).toEqual({ action: "turn_on", name: "living room lights" });
    });
  });

  it("allows owner to configure room privacy", async () => {
    const me = { id: "u-arnav", name: "Arnav", role: "owner" };
    render(<Home me={me} />);

    expect(await screen.findByText("Living Room")).toBeInTheDocument();
    const selects = screen.getAllByRole("combobox");
    expect(selects.length).toBeGreaterThan(0);

    await userEvent.selectOptions(selects[0], "u-marco");

    await waitFor(() => {
      const patchCall = calls.find((c) => c.url.startsWith("/v1/home/rooms/"));
      expect(patchCall).toBeDefined();
      expect(patchCall?.method).toBe("PATCH");
    });
  });

  it("flatmate does not see room privacy controls", async () => {
    const me = { id: "u-marco", name: "Marco", role: "flatmate" };
    render(<Home me={me} />);

    expect(await screen.findByText("Living Room")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).toBeNull();
  });
});

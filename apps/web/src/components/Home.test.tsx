import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Home } from "./Home";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const ROOMS: S["RoomOut"][] = [
  {
    id: "r-living",
    ha_area_id: "Living Room",
    name: "Living Room",
    private_to: null,
    access: [],
    devices: [
      { name: "living room lights", domain: "light", state: "off", area: "Living Room" },
      { name: "movie night", domain: "scene", state: "scening", area: "Living Room" },
    ],
  },
  {
    id: "r-hall",
    ha_area_id: "Hall",
    name: "Hall",
    private_to: null,
    access: [],
    devices: [
      { name: "hall light", domain: "light", state: "off", area: "Hall" },
      { name: "front door", domain: "lock", state: "locked", area: "Hall" },
    ],
  },
  {
    id: "r-bed",
    ha_area_id: "Arnav's Bedroom",
    name: "Arnav's Bedroom",
    private_to: "u-arnav",
    access: ["u-priya"],
    devices: [
      { name: "bedroom lamp", domain: "light", state: "off", area: "Arnav's Bedroom" },
    ],
  },
];

const PEOPLE: S["PersonName"][] = [
  { id: "u-arnav", display_name: "Arnav", role: "owner" },
  { id: "u-priya", display_name: "Priya", role: "partner" },
  { id: "u-marco", display_name: "Marco", role: "flatmate" },
];

// What core returns for each role: the owner sees everything, a flatmate sees no private room, no
// window blind and no privacy controls, and a guest sees nothing.
const FLATMATE_ROOMS: S["RoomOut"][] = [
  {
    ...ROOMS[0],
    devices: [ROOMS[0].devices[0], ROOMS[0].devices[1]],
  },
  ROOMS[1],
];
const OWNER_ROOMS: S["RoomOut"][] = [
  {
    ...ROOMS[0],
    devices: [
      ...ROOMS[0].devices,
      { name: "window blind", domain: "cover", state: "closed", area: "Living Room" },
    ],
  },
  ROOMS[1],
  ROOMS[2],
];
const ids: Record<string, string> = { owner: "u-arnav", partner: "u-priya", flatmate: "u-marco" };

type Call = { url: string; method: string; body: unknown };
let calls: Call[];

async function respond(request: Request): Promise<Response> {
  const json = (body: Body, status = 200) =>
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  const { pathname } = new URL(request.url);
  const m = request.method;

  const role = request.headers.get("X-Dev-User") ?? "";
  if (pathname === "/v1/home/rooms" && m === "GET") {
    return json(role === "owner" ? OWNER_ROOMS : role === "guest" ? [] : FLATMATE_ROOMS);
  }
  if (pathname === "/v1/me") return json({ id: ids[role] ?? "u-guest", display_name: role, role: role || "guest", personality: "composed", address: "", discord_linked: false, via_tailscale: true } satisfies S["MeOut"]);
  if (pathname === "/v1/home/people" && m === "GET") return json(PEOPLE);
  if (pathname === "/v1/home/actions" && m === "POST") {
    const { action } = (await request.clone().json()) as { action: string };
    if (action === "lock" && role === "flatmate") {
      return json({ text: "That needs Arnav's approval. I've sent them the details.", fake: true, waiting_approval: true } satisfies S["HomeActionOut"]);
    }
    return json({ text: "Turned on living room lights", fake: true, waiting_approval: false } satisfies S["HomeActionOut"]);
  }
  if (pathname.endsWith("/access")) return json({});
  if (pathname.includes("/access/")) return json({});
  if (pathname.startsWith("/v1/home/rooms/") && m === "PATCH") {
    return json({ id: "r-living", ha_area_id: "Living Room", name: "Living Room", private_to: "u-marco", access: [] } satisfies S["RoomRef"]);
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
    const me = { name: "Arnav", role: "owner" };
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
    const me = { name: "Arnav", role: "owner" };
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
    const me = { name: "Marco", role: "flatmate" };
    render(<Home me={me} />);

    expect(await screen.findByText("Living Room")).toBeInTheDocument();
    expect(screen.queryByRole("combobox")).toBeNull();
  });

  it("shows a flatmate the Lock button, the garage and alarm only as Core allows, and no editing", async () => {
    render(<Home me={{ name: "Marco", role: "flatmate" }} />);
    expect(await screen.findByText("front door")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Lock front door" })).toBeInTheDocument();
    expect(screen.queryByText("window blind")).toBeNull(); // not a flatmate's device
    expect(screen.queryByText("Arnav's Bedroom")).toBeNull(); // a private room is not listed
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("button", { name: /Unlock/i })).toBeNull(); // nobody gets an unlock button
  });

  it("shows the owner everything, including the blind, the private room and its list", async () => {
    render(<Home me={{ name: "Arnav", role: "owner" }} />);
    expect(await screen.findByText("window blind")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Close window blind" })).toBeInTheDocument();
    expect(await screen.findByText("Arnav's Bedroom")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Remove Priya from Arnav's Bedroom" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Unlock/i })).toBeNull();
  });

  it("shows a light as a toggle that reflects its state and flips it", async () => {
    render(<Home me={{ name: "Arnav", role: "owner" }} />);
    const off = await screen.findByRole("button", { name: "Turn on living room lights" }); // state is off
    expect(off).not.toHaveClass("on");
    expect(screen.queryByRole("button", { name: "Turn off living room lights" })).toBeNull();
    await userEvent.click(off);
    await waitFor(() => expect(calls.find((c) => c.url === "/v1/home/actions")?.body).toEqual({ action: "turn_on", name: "living room lights" }));
  });

  it("labels a private room with who is in it and a flatmate's lock room as asking for approval", async () => {
    const { unmount } = render(<Home me={{ name: "Arnav", role: "owner" }} />);
    expect(await screen.findByText("Private to Arnav, Priya")).toBeInTheDocument();
    unmount();
    render(<Home me={{ name: "Marco", role: "flatmate" }} />);
    expect(await screen.findByText("Lock asks for approval")).toBeInTheDocument();
  });

  it("calls a scene a scene, whatever state core reports, and offers only Activate", async () => {
    ROOMS[0].devices.push({ name: "movie night", domain: "scene", state: "scening", area: "Hall" });
    try {
      render(<Home me={{ name: "Arnav", role: "owner" }} />);
      expect(await screen.findByRole("button", { name: "Activate movie night" })).toBeInTheDocument();
      expect(screen.getByText("Scene")).toBeInTheDocument();
      expect(screen.queryByText(/scening/i)).toBeNull();
      expect(screen.queryByText(/Polled/)).toBeNull();
    } finally {
      ROOMS[0].devices.pop();
    }
  });

  it("shows a guest no rooms", async () => {
    render(<Home me={{ name: "Jess", role: "guest" }} />);
    expect(await screen.findByText("No rooms accessible to you.")).toBeInTheDocument();
  });

  it("says a lock request is waiting for approval instead of done", async () => {
    render(<Home me={{ name: "Marco", role: "flatmate" }} />);
    await userEvent.click(await screen.findByRole("button", { name: "Lock front door" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/approval/);
    expect(screen.getByRole("status")).not.toHaveTextContent(/locked/i);
  });

  it("lets the owner add and remove someone in a private room", async () => {
    render(<Home me={{ name: "Arnav", role: "owner" }} />);
    await userEvent.selectOptions(await screen.findByLabelText("Add someone to Arnav's Bedroom"), "u-marco");
    await waitFor(() => {
      const put = calls.find((c) => c.method === "PUT");
      expect(put?.url).toBe("/v1/home/rooms/r-bed/access");
      expect(put?.body).toEqual({ user_id: "u-marco" });
    });
    await userEvent.click(screen.getByRole("button", { name: "Remove Priya from Arnav's Bedroom" }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === "DELETE")?.url).toBe("/v1/home/rooms/r-bed/access/u-priya");
    });
  });
});

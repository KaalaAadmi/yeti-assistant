import type { Body } from "@yeti/api-client";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Lights } from "./Lights";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("@/passkey", () => ({ signWithPasskey: async () => ({ id: "signed" }) }));

const lamp: S["DeviceOut"] = { name: "Bedroom Lamp", domain: "light", state: "on", area: "Bedroom", brightness: 30 };
const ROOMS: S["RoomOut"][] = [{ id: "b", ha_area_id: "b", name: "Bedroom", private_to: "u1", access: [], devices: [lamp] }];
const definition: S["RoutineDef"] = {
  name: "Wind down",
  trigger: { type: "time", at: "22:30", offset_minutes: 0, minutes_before: 0 },
  days: "every",
  steps: [{ device: "Bedroom Lamp", action: "set", brightness: 30 }],
  only_if_home: false,
};
const saved = { id: "r1", definition, summary: "“Wind down”, every day at 22:30: Bedroom Lamp to 30%.", scope: "own", enabled: true };

let sent: { method: string; path: string; body: unknown }[];
let routines: S["HomeRoutineOut"][];
let own: boolean;
const json = (body: Body, status = 200) => new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  sent = [];
  routines = [saved];
  own = true;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    const text = await request.text();
    if (request.method !== "GET") sent.push({ method: request.method, path, body: text ? JSON.parse(text) : null });
    if (path === "/v1/home/rooms") return json(ROOMS);
    if (path === "/v1/home/routines" && request.method === "GET") return json({ routines, waiting: [] });
    if (path === "/v1/home/routines") return json({ approval_id: "a1", own, expires_at: "2026-12-22T22:00:00Z" }, 201);
    if (path.endsWith("/challenge")) return json({ challenge: "x" });
    if (path.endsWith("/decision")) return json({ ran: true, approval: { id: "a1", summary: "Save a routine", category: "other", area: null, status: "approved", expires_at: "2026-12-22T22:00:00Z", requested_by: "u1", approver_id: "u1", outcome: "ran", result: "Saved the routine “Wind down”." } } satisfies S["DecisionOut"]);
    if (request.method === "DELETE") return json(null, 204);
    return json(path.endsWith("/run") ? { demo: true } : saved);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const show = () => render(<Lights me={{ role: "owner", name: "Arnav" }} />);
const list = async () => screen.findByRole("region", { name: "Routines" });

test("the list shows each routine and switches it off", async () => {
  show();
  const card = await list();
  expect(await within(card).findByText("every day at 22:30: Bedroom Lamp to 30%.")).toBeInTheDocument();
  await userEvent.click(within(card).getByRole("button", { name: "Turn off Wind down" }));
  await waitFor(() => expect(sent.at(-1)).toEqual({ method: "PATCH", path: "/v1/home/routines/r1", body: { enabled: false } }));
});

test("saving a routine for your own room signs it at once with the passkey", async () => {
  routines = [];
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Make a routine with Bedroom Lamp" }));
  const editor = screen.getByRole("form", { name: "New routine" });
  await userEvent.type(within(editor).getByLabelText("Name"), "Wind down");
  fireEvent.change(within(editor).getByLabelText("Time"), { target: { value: "22:30" } });
  await userEvent.click(within(editor).getByRole("button", { name: "Add a step" }));
  const second = within(editor).getByRole("group", { name: "Step 2" });
  await userEvent.selectOptions(within(second).getByLabelText("Action"), "off");
  fireEvent.change(within(second).getByLabelText("At a later time"), { target: { value: "00:00" } });
  await userEvent.click(within(editor).getByLabelText("Weekdays"));
  await userEvent.click(within(editor).getByRole("button", { name: "Save" }));

  expect(await screen.findByRole("status")).toHaveTextContent("Saved the routine");
  expect(sent[0].body).toEqual({
    definition: {
      name: "Wind down",
      trigger: { type: "time", at: "22:30" },
      days: [0, 1, 2, 3, 4],
      only_if_home: false,
      steps: [
        { device: "Bedroom Lamp", action: "set", brightness: 30 },
        { device: "Bedroom Lamp", action: "off", at: "00:00" },
      ],
    },
  });
  expect(sent[1]).toEqual({ method: "POST", path: "/v1/approvals/a1/decision", body: { decision: "approve", proof: { kind: "passkey", credential: { id: "signed" } } } });
});

test("a shared routine is sent to Approvals and nothing is signed here", async () => {
  own = false;
  show();
  await userEvent.click(within(await list()).getByRole("button", { name: "Edit Wind down" }));
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Sent to Approvals");
  expect(sent).toHaveLength(1);
  expect((sent[0].body as { routine_id: string }).routine_id).toBe("r1");
});

test("run now and delete call their routes", async () => {
  show();
  await userEvent.click(within(await list()).getByRole("button", { name: "Edit Wind down" }));
  await userEvent.click(screen.getByRole("button", { name: "Run now" }));
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ method: "POST", path: "/v1/home/routines/r1/run" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Ran it. (demo data)");
  await userEvent.click(screen.getByRole("button", { name: "Delete routine" }));
  await waitFor(() => expect(sent.at(-1)).toMatchObject({ method: "DELETE", path: "/v1/home/routines/r1" }));
});

test("picking days one by one keeps the boxes, even when they make up the weekdays", async () => {
  show();
  await userEvent.click(await screen.findByRole("button", { name: "New routine" }));
  await userEvent.click(screen.getByLabelText("Pick days"));
  for (const day of ["Tue", "Wed", "Thu", "Fri"]) await userEvent.click(screen.getByLabelText(day));
  await userEvent.click(screen.getByLabelText("Sat"));
  expect(screen.getByLabelText("Sat")).toBeChecked();
});

test("a lapsed card's edit is asked for afresh", async () => {
  const bodies: unknown[] = [];
  const real = globalThis.fetch;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    if (request.method === "POST" && new URL(request.url).pathname === "/v1/home/routines") {
      bodies.push(JSON.parse(await request.text()));
      return bodies.length === 1 ? json({ detail: "No such routine" }, 404) : json({ approval_id: "a1", own: false, expires_at: "2999-01-01T00:00:00Z" }, 201);
    }
    return real(request);
  });
  render(<Lights me={{ role: "owner", name: "Arnav" }} edit={{ id: "r9", unsaved: true, definition: definition as never }} />);
  await userEvent.click(within(await screen.findByRole("form", { name: "New routine" })).getByRole("button", { name: "Save" }));
  await waitFor(() => expect(bodies).toHaveLength(2));
  expect(bodies[0]).toMatchObject({ routine_id: "r9" });
  expect(bodies[1]).not.toHaveProperty("routine_id");
});

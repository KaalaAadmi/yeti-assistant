import type { Body } from "@yeti/api-client";
import userEvent from "@testing-library/user-event";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { Approvals } from "./Approvals";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("@/passkey", () => ({
  passkeysSupported: () => true,
  createPasskey: async () => ({}),
  signWithPasskey: async () => ({}),
}));

const FRONT_DOOR = { server: "home-assistant", tool: "intent__HassTurnOn", input: { name: "front door" }, device: "front door lock" };
const row = (id: string, summary: string, status = "pending"): S["ApprovalOut"] => ({ requested_by: null, approver_id: null, action: FRONT_DOOR, id, category: "shared_house", area: "house_devices", result: null, summary, status, outcome: null, expires_at: "2030-01-01T00:00:00Z" });

class FakeSocket {
  static all: FakeSocket[] = [];
  onmessage: ((m: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  constructor(public url: string) {
    FakeSocket.all.push(this);
  }
  send(event: object) {
    this.onmessage?.({ data: JSON.stringify(event) });
  }
  close() {}
}

let waiting: S["ApprovalOut"][];
let listCalls: number;

beforeEach(() => {
  FakeSocket.all = [];
  listCalls = 0;
  waiting = [];
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL((input instanceof Request ? input : new Request(input, init)).url);
    const json = (body: Body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
    if (pathname === "/v1/events/ticket") return json({ ticket: "tk" });
    if (pathname === "/v1/approvals") return listCalls++, json(waiting);
    if (pathname === "/v1/passkeys") return json({ count: 1 } satisfies S["PasskeyCount"]);
    return new Response("{}", { status: 404 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function open() {
  render(<Approvals me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  await waitFor(() => expect(FakeSocket.all).toHaveLength(1));
  act(() => FakeSocket.all[0].send({ type: "ready" }));
  await screen.findByText("Nothing is waiting for you.");
}

test("a new approval appears when approval.created arrives, with no reload", async () => {
  await open();
  waiting = [row("a1", "Lock the front door")];
  act(() => FakeSocket.all[0].send({ type: "approval.created", approval_id: "a1", turn_id: "t1" }));
  expect(await screen.findByText("Lock the front door")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
});

test("the front door request is in plain words, with the raw lines folded", async () => {
  waiting = [row("a1", "Lock front door")];
  render(<Approvals me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  expect(await screen.findByText("Device: Front door lock")).toBeInTheDocument();
  expect(screen.getByText("Action: Lock")).toBeInTheDocument();
  expect(screen.getByText("Signed by: This browser · Passkey")).toBeInTheDocument();
  const details = screen.getByText("Details").closest("details")!;
  expect(details).not.toHaveAttribute("open");
  expect(details).toHaveTextContent("Tool: intent__HassTurnOn");
});

test("a decided approval loses its buttons when approval.decided arrives", async () => {
  waiting = [row("a1", "Lock the front door")];
  render(<Approvals me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  await screen.findByRole("button", { name: "Approve" });
  await waitFor(() => expect(FakeSocket.all).toHaveLength(1));
  waiting = [{ ...row("a1", "Lock the front door", "approved"), result: "Door locked." }];
  act(() => FakeSocket.all[0].send({ type: "approval.decided", approval_id: "a1", turn_id: "t1", status: "approved", outcome: "ran" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument());
  expect(screen.queryByText("Door locked.")).not.toBeInTheDocument(); // it left the Waiting tab
  await userEvent.click(screen.getByRole("tab", { name: "Decided" }));
  expect(await screen.findByText("Door locked.")).toBeInTheDocument();
  expect(screen.getByRole("tab", { name: /^Waiting · 0/ })).toBeInTheDocument();
});

test("a link request arrives live on link.requested", async () => {
  await open();
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL((input instanceof Request ? input : new Request(input, init)).url);
    const json = (body: Body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
    if (pathname === "/v1/discord/link-requests") return json([{ id: "r1", discord_name: "marco#1", expires_at: "2030-01-01T00:00:00Z" }] satisfies S["LinkRequestOut"][]);
    if (pathname === "/v1/approvals") return json([]);
    if (pathname === "/v1/passkeys") return json({ count: 1 } satisfies S["PasskeyCount"]);
    return new Response("{}", { status: 404 });
  });
  act(() => FakeSocket.all[0].send({ type: "link.requested" }));
  expect(await screen.findByText("Link Discord account marco#1 to you?")).toBeInTheDocument();
});

test("a browser added after the first says it waits for an approval", async () => {
  vi.stubGlobal("navigator", { ...navigator, credentials: { create: vi.fn() } });
  const passkey = await import("@/passkey");
  vi.spyOn(passkey, "passkeysSupported").mockReturnValue(true);
  vi.spyOn(passkey, "createPasskey").mockResolvedValue({});
  vi.stubGlobal("fetch", async (input: Request) => {
    const { pathname } = new URL(input.url);
    const json = (body: Body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
    if (pathname === "/v1/passkeys/options") return json({ challenge: "c" });
    if (pathname === "/v1/passkeys") return json(input.method === "GET" ? { count: 0 } : { count: 1, pending: true, code: "7C1A" });
    return json([]);
  });
  render(<Approvals me={{ role: "owner", name: "Arnav" }} />);
  await userEvent.click(await screen.findByRole("button", { name: /register/i }));
  expect(await screen.findByText(/Approve this browser with a device you already use.*code 7C1A/)).toBeInTheDocument();
});

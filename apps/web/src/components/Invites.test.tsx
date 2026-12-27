import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import Page from "@/app/join/page";

import { People } from "./People";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

let sent: { method: string; path: string; body: any }[];
let joins: number;
const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const invite: S["InviteOut"] = { id: "i1", display_name: "Sam", role: "flatmate", grants: ["shared_lists"], expires_at: new Date(Date.now() + 23.5 * 3600_000).toISOString() };

beforeEach(() => {
  sent = [];
  joins = 0;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const path = new URL(request.url).pathname;
    const text = await request.text();
    if (request.method !== "GET") sent.push({ method: request.method, path, body: text ? JSON.parse(text) : null });
    if (path === "/v1/people/invites") return json(request.method === "POST" ? ({ approval_id: "a1" } satisfies S["Asked"]) : [invite]);
    if (path === "/v1/people/invites/i1") return json({ approval_id: "a2" });
    if (path === "/v1/people/invites/i1/link") return json({ url: "http://localhost:3000/join#tok", qr: "data:image/png;base64,AAAA" } satisfies S["InviteLink"]);
    if (path === "/v1/people" && request.method === "GET") return json([{ id: "p1", display_name: "Marco", email: null, role: "flatmate", grants: [], version: "v1", discord_linked: false }] satisfies S["PersonOut"][]);
    if (path === "/v1/people/p1") return json({ approval_id: "a3" });
    if (path === "/v1/join") return ++joins > 1 ? json({ detail: "That invite link doesn't work." }, 404) : json({ display_name: "Sam", role: "flatmate" });
    return json([]);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

const me = { id: "1", name: "Arnav", role: "owner" } as never;

test("add someone asks for approval; an open invite shows its link and QR only when asked", async () => {
  render(<People me={me} />);
  const form = await screen.findByRole("form", { name: "Add someone" });
  await userEvent.type(within(form).getByLabelText("Name"), "Sam");
  await userEvent.click(within(form).getByRole("checkbox", { name: "Lists" }));
  await userEvent.click(within(form).getByRole("button", { name: "Create invite" }));
  await waitFor(() => expect(sent).toEqual([{ method: "POST", path: "/v1/people/invites", body: { display_name: "Sam", role: "flatmate", grants: ["shared_lists"] } }]));
  expect(screen.getByRole("status")).toHaveTextContent("Approve it in Approvals");

  const open = screen.getByRole("region", { name: "Invited" });
  expect(within(open).getByText(/ends in 23 h/)).toBeInTheDocument();
  expect(screen.queryByRole("img", { name: /QR code/ })).not.toBeInTheDocument();
  await userEvent.click(within(open).getByRole("button", { name: "Show Sam's link" }));
  expect(await within(open).findByRole("img", { name: "QR code for Sam's invite" })).toHaveAttribute("src", "data:image/png;base64,AAAA");
  expect(within(open).getByText("http://localhost:3000/join#tok")).toBeInTheDocument();
  await userEvent.click(within(open).getByRole("button", { name: "Cancel Sam's invite" }));
  await waitFor(() => expect(sent.at(-1)!.method).toBe("DELETE"));
});

test("changing a grant or removing someone only asks for approval", async () => {
  vi.stubGlobal("confirm", () => true);
  render(<People me={me} />);
  const row = (await screen.findByText("Marco")).closest("tr")!;
  await userEvent.click(within(row).getByRole("checkbox", { name: "Lists" }));
  expect(await screen.findByText("Approve the change for Marco in Approvals.")).toBeInTheDocument();
  expect(within(row).getByRole("checkbox", { name: "Lists" })).not.toBeChecked();
  await userEvent.click(within(row).getByRole("button", { name: "Remove" }));
  expect(await screen.findByText("Approve removing Marco in Approvals.")).toBeInTheDocument();
  expect(sent.map((s) => s.method)).toEqual(["PATCH", "DELETE"]);
});

test("the join page uses the link only on a tap, then forgets the token", async () => {
  window.history.replaceState(null, "", "/join#tok");
  render(<Page />);
  const button = screen.getByRole("button", { name: "Join" });
  expect(sent).toEqual([]);
  await userEvent.click(button);
  expect(await screen.findByText(/Welcome, Sam/)).toBeInTheDocument();
  expect(sent).toEqual([{ method: "POST", path: "/v1/join", body: { token: "tok" } }]);
  expect(window.location.hash).toBe("");
});

test("a dead link says to ask Arnav", async () => {
  joins = 1;
  window.history.replaceState(null, "", "/join#tok");
  render(<Page />);
  await userEvent.click(screen.getByRole("button", { name: "Join" }));
  expect(await screen.findByText("That invite link doesn't work.")).toBeInTheDocument();
});

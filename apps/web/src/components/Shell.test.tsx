import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Shell } from "./Shell";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const USERS: S["DevUser"][] = [
  { id: "1", display_name: "Arnav", role: "owner" },
  { id: "2", display_name: "Priya", role: "partner" },
  { id: "3", display_name: "Marco", role: "flatmate" },
  { id: "4", display_name: "Jess", role: "guest" },
];

const sse = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const DONE: S["ChatDone"] = { turn_id: "t1", conversation_id: "c1", data_class: "personal", demo: true, status: "ok", cut_off: false, spoken: null, sources: [] };

type Call = { url: string; method: string; headers: Record<string, string>; body?: string };
let calls: Call[];

function respond(url: string, method: string): Response {
  const json = (body: Body, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  if (url.endsWith("/v1/auth/config")) return json({ dev_login: true, issuer: null, client_id: null });
  if (url.endsWith("/v1/dev/users")) return json(USERS);
  if (url.endsWith("/v1/dev/sign-in") && method === "POST") return new Response(null, { status: 204 });
  if (url.endsWith("/v1/conversations")) return json([]);
  if (url.endsWith("/v1/chat"))
    return new Response(
      sse("text", { text: "Done, " }) + sse("text", { text: "lights on." }) + sse("done", DONE),
      { headers: { "Content-Type": "text/event-stream" } },
    );
  if (url.endsWith("/v1/health/connectors"))
    return json([{ name: "home-assistant", state: "fake", host: null }] satisfies S["ConnectorState"][]);
  if (url.endsWith("/v1/admin/credentials/reload") && method === "POST")
    return json({ source: "cache", items: ["a", "b"] } satisfies S["Reloaded"]);
  return json({}, 404);
}

beforeEach(() => {
  calls = [];
  window.sessionStorage.clear();
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    calls.push({
      url: request.url,
      method: request.method,
      headers: Object.fromEntries(request.headers),
      body: init?.body as string | undefined,
    });
    return respond(request.url, request.method);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("the picker lists the four fake people and signing in as one shows the chat", async () => {
  render(<Shell />);
  for (const name of ["Arnav", "Priya", "Marco", "Jess"])
    expect(await screen.findByRole("button", { name: new RegExp(name) })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Priya/ }));
  expect(await screen.findByLabelText("Message")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Connectors" })).not.toBeInTheDocument();
});

test("picking who you are tells core you signed in, as that person", async () => {
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name: /Priya/ }));
  await screen.findByLabelText("Message");
  const signIn = calls.find((c) => c.url.endsWith("/v1/dev/sign-in"))!;
  expect(signIn.method).toBe("POST");
  expect(signIn.headers["x-dev-user"]).toBe("partner");
});

test("sending a message streams the reply, marks demo data and sends the dev user", async () => {
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name: /Priya/ }));
  await userEvent.type(await screen.findByLabelText("Message"), "turn on the living room lights");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText(/Done, lights on\./)).toBeInTheDocument();
  expect(await screen.findByText("(demo data)")).toBeInTheDocument();
  const chat = calls.find((c) => c.url.endsWith("/v1/chat"))!;
  expect(chat.headers["x-dev-user"]).toBe("partner");
  expect(JSON.parse(chat.body!)).toEqual({ message: "turn on the living room lights", conversation_id: null });
});

test("a failed reply is shown as a plain sentence", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : String(input);
    if (url.endsWith("/v1/chat")) return new Response("", { status: 500 });
    return respond(url, "GET");
  });
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name: /Marco/ }));
  await userEvent.type(await screen.findByLabelText("Message"), "hi");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Something went wrong on the server. Please try again.")).toBeInTheDocument();
});

test("only the owner has a Connectors page, with a reload button", async () => {
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name: /Arnav/ }));
  await userEvent.click(await screen.findByRole("button", { name: "Connectors" }));
  expect(await screen.findByText("home-assistant")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Reload credentials" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Credentials reloaded from the cache: 2 items."));
  const reload = calls.find((c) => c.url.endsWith("/reload"))!;
  expect(reload.headers["x-dev-user"]).toBe("owner");
});

test("when core says dev login is off there is no picker, only the house account", async () => {
  vi.resetModules(); // what core said is remembered for the page's life
  const asked: string[] = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL) => {
    asked.push(String(input instanceof Request ? input.url : input));
    return new Response(JSON.stringify({ dev_login: false, issuer: "https://auth.test/o/", client_id: "yeti" }));
  });
  const { Shell: Fresh } = await import("./Shell");
  render(<Fresh />);
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
  expect(asked.filter((u) => u.includes("/v1/dev/"))).toEqual([]);
});

async function signInAs(name: RegExp) {
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name }));
  await screen.findByLabelText("Message");
}
const navButtons = () => within(screen.getByRole("navigation", { name: "Main" })).getAllByRole("button").map((b) => b.textContent);

test("the sidebar shows the owner every screen, with House as its own group", async () => {
  await signInAs(/Arnav/);
  expect(navButtons()).toEqual(["Chat", "Today", "Approvals", "Home", "Routines", "Lists", "Reminders", "Notes", "Memory", "Wardrobe", "Media", "People", "Connectors", "Services", "System", "Usage", "History", "Proposals"]);
  expect(screen.getByText("House")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Settings" })).toBeInTheDocument();
});

test("a flatmate sees History but not the owner's three, and a guest sees only Chat", async () => {
  await signInAs(/Marco/);
  expect(navButtons()).toEqual(["Chat", "Today", "Approvals", "Home", "Routines", "Lists", "Reminders", "Notes", "Memory", "Media", "History"]);
  cleanup();
  window.sessionStorage.clear();
  await signInAs(/Jess/);
  expect(navButtons()).toEqual(["Chat"]);
  expect(screen.queryByRole("button", { name: "Settings" })).not.toBeInTheDocument();
  expect(screen.getByText(/You are a guest/)).toBeInTheDocument();
});

test("the person card shows the initial, name and role", async () => {
  await signInAs(/Priya/);
  expect(screen.getByText("P")).toBeInTheDocument();
  expect(screen.getByText("partner")).toBeInTheDocument();
});

test("the Approvals badge counts pending approvals and link requests", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    if (r.url.endsWith("/v1/approvals")) return new Response(JSON.stringify([{ id: "a", status: "pending" }, { id: "c", status: "pending" }, { id: "b", status: "approved" }]), { headers: { "Content-Type": "application/json" } });
    if (r.url.endsWith("/v1/discord/link-requests")) return new Response(JSON.stringify([{ id: "l1" }]), { headers: { "Content-Type": "application/json" } });
    return respond(r.url, r.method);
  });
  await signInAs(/Marco/);
  expect(await screen.findByRole("button", { name: /^Approvals\s*3$/ })).toBeInTheDocument();
});

test("the menu button opens and closes the sheet below 900 px", async () => {
  await signInAs(/Marco/);
  const side = document.querySelector(".side")!;
  expect(side).not.toHaveClass("open");
  await userEvent.click(screen.getByRole("button", { name: "Menu" }));
  expect(side).toHaveClass("open");
  await userEvent.click(within(side as HTMLElement).getByRole("button", { name: "Lists" }));
  expect(side).not.toHaveClass("open");
});

test("the picker asks who is talking and shows each person's initial and role", async () => {
  render(<Shell />);
  expect(await screen.findByRole("heading", { level: 1, name: /talking to YETI/ })).toBeInTheDocument();
  const marco = await screen.findByRole("button", { name: /Marco/ });
  expect(within(marco).getByText("M")).toBeInTheDocument();
  expect(within(marco).getByText("(flatmate)")).toBeInTheDocument();
});

test("a /wardrobe address gives a flatmate nothing", async () => {
  window.history.pushState({}, "", "/wardrobe");
  await signInAs(/Marco/);
  expect(screen.queryByText(/wardrobe/i)).not.toBeInTheDocument();
  window.history.pushState({}, "", "/");
});

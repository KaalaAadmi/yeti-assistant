import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Shell } from "./Shell";

const USERS = [
  { id: "1", display_name: "Arnav", role: "owner" },
  { id: "2", display_name: "Priya", role: "partner" },
  { id: "3", display_name: "Marco", role: "flatmate" },
  { id: "4", display_name: "Jess", role: "guest" },
];

const sse = (name: string, data: object) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const DONE = { turn_id: "t1", conversation_id: "c1", data_class: "personal", demo: true, status: "ok" };

type Call = { url: string; method: string; headers: Record<string, string>; body?: string };
let calls: Call[];

function respond(url: string, method: string): Response {
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  if (url.endsWith("/v1/dev/users")) return json(USERS);
  if (url.endsWith("/v1/dev/sign-in") && method === "POST") return new Response(null, { status: 204 });
  if (url.endsWith("/v1/conversations")) return json([]);
  if (url.endsWith("/v1/chat"))
    return new Response(
      sse("text", { text: "Done, " }) + sse("text", { text: "lights on." }) + sse("done", DONE),
      { headers: { "Content-Type": "text/event-stream" } },
    );
  if (url.endsWith("/v1/health/connectors"))
    return json([{ name: "home-assistant", state: "fake", host: null }]);
  if (url.endsWith("/v1/admin/credentials/reload") && method === "POST")
    return json({ source: "cache", items: ["a", "b"] });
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

test("when dev login is off the picker says so", async () => {
  vi.stubGlobal("fetch", async () => new Response("{}", { status: 404 }));
  render(<Shell />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Dev login is switched off");
});

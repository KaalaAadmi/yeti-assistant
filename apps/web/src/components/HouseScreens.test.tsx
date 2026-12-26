import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Services, System, Usage } from "./House";
import { Shell } from "./Shell";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("./Requests", () => ({ Requests: () => null }));
vi.mock("@/api/events", () => ({ watchEvents: () => () => {} }));

const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const row = (name: string, state: string): S["ServiceRow"] => ({ name, state, host: "homelab", connected: state.startsWith("live") });
let data: Record<string, unknown>;

beforeEach(() => {
  window.sessionStorage.clear();
  data = {
    "/v1/services": { connectors: [row("wardrobe", "fake"), row("home-assistant", "live")], found: [{ name: "Mealie", box: "K8 Plus", port: 9925 }], scan_available: true, demo: true } satisfies S["Services"],
    "/v1/system": { checks: [{ name: "Database", up: true }, { name: "Valkey", up: false }], connectors: [row("tfi", "off (unreachable)")], backup: { at: "2026-12-22T02:30:00Z", ok: true, step: null, ok_at: "2026-12-22T02:30:00Z" } } satisfies S["System"],
    "/v1/usage": { month: "2026-12", turns: 12, private_turns: 3, roles: [{ role: "yeti-fast", turns: 9 }], spend_usd: null, budget_usd: null } satisfies S["Usage"],
    "/v1/auth/config": { dev_login: true, issuer: null, client_id: null },
    "/v1/dev/users": [{ id: "1", display_name: "Arnav", role: "owner" }, { id: "2", display_name: "Marco", role: "flatmate" }] satisfies S["DevUser"][],
  };
  vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL) => {
    const path = new URL(input instanceof Request ? input.url : String(input)).pathname;
    return path in data ? json(data[path] as Body) : json([]);
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { id: "1", name: "Arnav", role: "owner" } as never;

test("Services lists what is connected and marks a made-up scan", async () => {
  render(<Services me={me} />);
  const found = await screen.findByRole("region", { name: "Found, not connected" });
  expect(within(found).getByText("Mealie")).toBeInTheDocument();
  expect(screen.getByText("(demo data)")).toBeInTheDocument();
  expect(screen.getByText("Connected")).toBeInTheDocument();
  expect(screen.getByText("Made-up data")).toBeInTheDocument();
});

test("Check again says when the reload failed, and not when it worked", async () => {
  const failed = "Check again didn't work. What you see is from before.";
  render(<Services me={me} />);
  await screen.findByText("Mealie");
  const answer = vi.mocked(globalThis.fetch);
  vi.stubGlobal("fetch", async (input: Request) => (input.method === "POST" ? json({}, 503) : answer(input)));
  await userEvent.click(screen.getByRole("button", { name: "Check again" }));
  expect(await screen.findByText(failed)).toBeInTheDocument();
  vi.stubGlobal("fetch", async (input: Request) => (input.method === "POST" ? json({ source: "vault", items: [] } satisfies S["Reloaded"]) : answer(input)));
  await userEvent.click(screen.getByRole("button", { name: "Check again" }));
  await vi.waitFor(() => expect(screen.queryByText(failed)).not.toBeInTheDocument());
});

test("System shows what is down, and offers no restart", async () => {
  render(<System me={me} />);
  expect((await screen.findByText("Valkey")).closest("li")).toHaveTextContent("Down");
  expect(screen.getByText("Database").closest("li")).toHaveTextContent("Up");
  expect(screen.getByText("Unreachable")).toBeInTheDocument();
  expect(screen.getByText("Last backup").closest("li")).toHaveTextContent("OK, 22 Dec");
  expect(screen.queryByRole("button", { name: /restart/i })).not.toBeInTheDocument();
});

test("Usage says not available, never zero, when LiteLLM keeps no spend", async () => {
  render(<Usage me={me} />);
  expect(await screen.findByText("Not available")).toBeInTheDocument();
  expect(screen.queryByText(/\$0/)).not.toBeInTheDocument();
  expect(screen.getByText("yeti-fast").closest("li")).toHaveTextContent("9");
});

test("only the owner is offered the three pages", async () => {
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name: /Marco/ }));
  await screen.findByLabelText("Message");
  for (const name of ["Services", "System", "Usage"]) expect(screen.queryByRole("button", { name })).not.toBeInTheDocument();
  cleanup();
  window.sessionStorage.clear();
  render(<Shell />);
  await userEvent.click(await screen.findByRole("button", { name: /Arnav/ }));
  for (const name of ["Services", "System", "Usage"]) expect(await screen.findByRole("button", { name })).toBeInTheDocument();
});

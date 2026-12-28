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
const held: S["TimetableStatus"] = { mode: "live", checking: false, result: "current", dated: "2026-12-21", version: "v7", checked_at: "2026-12-22T03:30:00Z" };

beforeEach(() => {
  window.sessionStorage.clear();
  data = {
    "/v1/services": { connectors: [row("wardrobe", "fake"), row("home-assistant", "live")], found: [{ name: "Mealie", box: "K8 Plus", port: 9925 }], scan_available: true, demo: true } satisfies S["Services"],
    "/v1/system": { checks: [{ name: "Database", up: true }, { name: "Valkey", up: false }], connectors: [row("tfi", "off (unreachable)")], backup: { at: "2026-12-22T02:30:00Z", ok: true, step: null, ok_at: "2026-12-22T02:30:00Z" }, timetable: held } satisfies S["System"],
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

test("System shows the timetable's date, and a refresh says Checking until it is done", async () => {
  render(<System me={me} />);
  const card = await screen.findByRole("region", { name: "Bus and Luas timetable" });
  expect(card).toHaveTextContent(/Published 21 Dec · version v7 · checked 22 Dec,? 03:30/);
  expect(card).toHaveTextContent("Up to date");
  const answer = vi.mocked(globalThis.fetch);
  const system = data["/v1/system"] as S["System"];
  const posted: string[] = [];
  vi.stubGlobal("fetch", async (input: Request) => {
    if (input.method !== "POST") return answer(input);
    posted.push(new URL(input.url).pathname);
    data["/v1/system"] = { ...system, timetable: { ...held, checking: true } };
    return json({ ...held, checking: true });
  });
  await userEvent.click(within(card).getByRole("button", { name: "Refresh timetable" }));
  expect(await within(card).findByText("Checking…")).toBeInTheDocument();
  expect(within(card).getByRole("button", { name: "Refresh timetable" })).toBeDisabled();
  expect(posted).toEqual(["/v1/system/timetable/refresh"]);
  data["/v1/system"] = { ...system, timetable: { ...held, result: "failed" } };
  expect(await within(card).findByText("Couldn’t download: try again later", {}, { timeout: 4000 })).toBeInTheDocument();
}, 10000);

test("a made-up timetable is marked, with nothing to refresh", async () => {
  data["/v1/system"] = { ...(data["/v1/system"] as S["System"]), timetable: { ...held, mode: "demo", result: null, dated: null, version: null, checked_at: null } };
  render(<System me={me} />);
  expect(await screen.findByText("(demo data)")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Refresh timetable" })).not.toBeInTheDocument();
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

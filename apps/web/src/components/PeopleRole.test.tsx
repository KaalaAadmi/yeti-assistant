import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import type { Body, components } from "@yeti/api-client";

import { People } from "./People";

type S = components["schemas"];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("the owner changes someone's role, which waits for approval", async () => {
  const marco: S["PersonOut"] = { id: "2", display_name: "Marco", role: "flatmate", grants: [], discord_linked: false, discord_name: null, email: null, version: "v1" };
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (input: Request) => {
    const json = (body: Body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
    if (input.method !== "GET") {
      sent.push([input.method, new URL(input.url).pathname, await input.clone().json()]);
      return json({ approval_id: "a1" });
    }
    return json(new URL(input.url).pathname === "/v1/people" ? [marco] : []);
  });
  render(<People me={{ role: "owner", name: "Arnav" }} />);
  await userEvent.selectOptions(await screen.findByLabelText("Marco's role"), "partner");
  await waitFor(() => expect(sent).toEqual([["PATCH", "/v1/people/2", { role: "partner", version: "v1" }]]));
});

test("a change from a stale page says why and reloads what core holds", async () => {
  const marco: S["PersonOut"] = { id: "2", display_name: "Marco", role: "flatmate", grants: [], discord_linked: false, discord_name: null, email: null, version: "v1" };
  let reads = 0;
  vi.stubGlobal("fetch", async (input: Request) => {
    const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    if (input.method !== "GET") return json({ detail: "Marco changed since this page was loaded, so nothing was asked. Check and try again." }, 409);
    if (new URL(input.url).pathname !== "/v1/people") return json([]);
    return json([reads++ ? { ...marco, role: "partner", version: "v2" } : marco]);
  });
  render(<People me={{ role: "owner", name: "Arnav" }} />);
  await userEvent.selectOptions(await screen.findByLabelText("Marco's role"), "guest");
  expect(await screen.findByText(/Marco changed since this page was loaded/)).toBeInTheDocument();
  await waitFor(() => expect(screen.getByLabelText("Marco's role")).toHaveValue("partner"));
});

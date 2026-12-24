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
  const marco: S["PersonOut"] = { id: "2", display_name: "Marco", role: "flatmate", grants: [], discord_linked: false, discord_name: null, email: null };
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
  await waitFor(() => expect(sent).toEqual([["PATCH", "/v1/people/2", { role: "partner" }]]));
});

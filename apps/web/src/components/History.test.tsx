import { cleanup, render, screen } from "@testing-library/react";
import { afterEach } from "vitest";

import { History } from "./History";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("another person's private request shows the mask in the private style", async () => {
  const row: S["HistoryEntry"] = {
    id: "h1", user_id: "u2", user_name: "Marco", channel: "web", status: "ok", data_class: "private",
    input_text: "Private request", reply_text: "Private request", masked: true, used_fake_data: false,
    created_at: "2026-12-22T10:00:00Z", tool_calls: [],
  };
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify([row]), { headers: { "Content-Type": "application/json" } }));
  render(<History me={{ role: "owner", name: "Arnav" }} />);
  const [summary] = await screen.findAllByText("Private request");
  expect(summary).toHaveClass("chip", "private");
  expect(screen.getAllByText("Private request")).toHaveLength(1); // no reply under it
  expect(screen.getByText("Marco")).toBeInTheDocument();
});

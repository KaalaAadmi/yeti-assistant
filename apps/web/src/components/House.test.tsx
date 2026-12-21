import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Connectors } from "./Connectors";

function serve(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL((input instanceof Request ? input : new Request(input, init)).url);
    return new Response(JSON.stringify(routes[pathname] ?? {}), { status: pathname in routes ? 200 : 404, headers: { "Content-Type": "application/json" } });
  });
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const owner = { name: "Arnav", role: "owner" };

describe("Connectors", () => {
  it("shows core's state string as a chip, coloured by live or off", async () => {
    serve({ "/v1/health/connectors": [{ name: "sherpa", state: "live (read-only)", host: "h" }, { name: "kan", state: "off (unreachable)", host: null }] });
    render(<Connectors me={owner} />);
    expect(await screen.findByText("live (read-only)")).toHaveClass("chip", "ok");
    expect(screen.getByText("off (unreachable)")).toHaveClass("chip", "warn-chip");
  });
});

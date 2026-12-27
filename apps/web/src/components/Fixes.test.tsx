import { cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Approvals } from "./Approvals";
import { Media } from "./Media";
import { TodayScreen } from "./Today";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("@/api/events", () => ({ watchEvents: () => () => undefined }));

function serve(routes: Record<string, unknown>) {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL((input instanceof Request ? input : new Request(input, init)).url);
    const body = routes[pathname];
    return new Response(JSON.stringify(body ?? {}), { status: body === undefined ? 404 : 200, headers: { "Content-Type": "application/json" } });
  });
}
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const owner = { name: "Arnav Example", role: "owner" };
const today: S["TodayOut"] = { brief: null, leave_by: null, office_week: { week_start: "2026-12-21", days: [], done: 0, target: 3 }, reminders: [], shopping_open: 0 };
const me = (address: string | null): S["MeOut"] => ({ id: "1", display_name: "Arnav Example", role: "owner", personality: "composed", address, discord_linked: false, via_tailscale: true });
const asked = (expires_at: string): S["ApprovalOut"][] => [{ area: null, requested_by: null, approver_id: null, id: "a", category: "shared_house", summary: "Lock the door", status: "pending", expires_at, action: null }];

describe("fixes from the 21 Dec screenshots", () => {
  it("offers no Approve on an expired approval, and says it expired", async () => {
    serve({ "/v1/approvals": asked("2020-01-01T00:00:00Z") });
    render(<Approvals me={owner} />);
    expect(await screen.findByText(/^Expired at/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.getByRole("tab", { name: "Waiting · 0" })).toBeInTheDocument();
  });

  it("names the approval category in words", async () => {
    serve({ "/v1/approvals": asked("2099-01-01T00:00:00Z") });
    render(<Approvals me={owner} />);
    expect(await screen.findByText("Shared house")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeInTheDocument();
  });

  it("greets by Call me, else by first name", async () => {
    serve({ "/v1/today": today, "/v1/me": me("sir") });
    render(<TodayScreen me={owner} />);
    expect(await screen.findByRole("heading", { name: /, sir$/ })).toBeInTheDocument();
    cleanup();
    serve({ "/v1/today": today, "/v1/me": me(null) });
    render(<TodayScreen me={owner} />);
    expect(await screen.findByRole("heading", { name: /, Arnav$/ })).toBeInTheDocument();
  });

  it("puts demo data in a chip and gives a status its word", async () => {
    serve({ "/v1/media/requests": { fake: true, requests: [{ id: 1, kind: "movie", title: "Dune", year: 2021, status: "deleted" }] } satisfies S["MediaRequests"], "/v1/media/downloads": { downloads: [], fake: true } satisfies S["MediaDownloads"] });
    render(<Media me={{ name: "Marco", role: "flatmate" }} />);
    expect(await screen.findByText("Removed")).toHaveClass("chip");
    expect(screen.getByText("Demo data")).toHaveClass("chip");
    expect(screen.queryByText(/waits for .* approval/)).toBeNull(); // PRD: media requests need no approval
  });

  it("never lets hover repaint the active nav item", () => {
    const css = readFileSync("src/app/globals.css", "utf8");
    for (const rule of css.match(/^\.side[^{]*:hover[^{]*/gm) ?? [""]) expect(rule).toContain(':not([aria-current="true"])');
  });
});

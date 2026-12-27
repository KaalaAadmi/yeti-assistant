import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Connectors } from "./Connectors";
import { History } from "./History";
import { Proposals } from "./Proposals";
import { Settings } from "./Settings";
import { Toasts } from "./Toasts";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

let push: (e: object) => void;
vi.mock("@/api/events", () => ({ watchEvents: (_: string, on: (e: object) => void) => ((push = on), () => undefined) }));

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
    serve({ "/v1/health/connectors": [{ name: "sherpa", state: "live (read-only)", host: "h" }, { name: "kan", state: "off (unreachable)", host: null }] satisfies S["ConnectorState"][] });
    render(<Connectors me={owner} />);
    expect(await screen.findByText("live (read-only)")).toHaveClass("chip", "ok");
    expect(screen.getByText("off (unreachable)")).toHaveClass("chip", "warn-chip");
  });
});

const turn = (id: string, status: string, channel: string): S["HistoryEntry"] => ({ id, user_id: "u2", data_class: "personal", used_fake_data: false, user_name: "Marco", channel, input_text: `ask ${id}`, reply_text: null, masked: false, status, created_at: "2026-03-05T08:12:00Z", tool_calls: [] });

describe("History", () => {
  it("shows Dublin's time, labelled, on a device in India", async () => {
    vi.stubEnv("TZ", "Asia/Kolkata");
    serve({ "/v1/history": [turn("one", "ok", "ios")] });
    render(<History me={owner} />);
    expect(await screen.findByText("5 Mar 08:12 Dublin")).toBeInTheDocument();
    vi.unstubAllEnvs();
  });

  it("says the surface and outcome in words, with an Irish date", async () => {
    serve({ "/v1/history": [turn("one", "awaiting_approval", "ios")] });
    render(<History me={owner} />);
    expect(await screen.findByText("Phone")).toHaveClass("chip");
    expect(screen.getByText("Waiting")).toBeInTheDocument();
    expect(screen.getByText(/^5 Mar 08:12( Dublin)?$/)).toBeInTheDocument();
  });

  it("narrows to failures", async () => {
    serve({ "/v1/history": [turn("good", "ok", "web"), turn("bad", "error", "web")] });
    render(<History me={owner} />);
    await userEvent.click(await screen.findByRole("tab", { name: "Failures" }));
    expect(screen.getByText("ask bad")).toBeInTheDocument();
    expect(screen.queryByText("ask good")).toBeNull();
  });
});

describe("Proposals", () => {
  it("shows Approve and Reject, and keeps the path in each button's name", async () => {
    serve({ "/v1/proposals": [{ id: "p", target_path: "Home/Heating.md", reason: "r", diff: "+++ b\n+on\n-off", status: "open" }] });
    render(<Proposals me={owner} />);
    expect(await screen.findByRole("button", { name: "Approve Home/Heating.md" })).toHaveTextContent(/^Approve$/);
    expect(screen.getByRole("button", { name: "Reject Home/Heating.md" })).toHaveTextContent(/^Reject$/);
    expect(screen.getByRole("heading", { level: 1, name: "Proposals" })).toBeInTheDocument();
  });
});

describe("Settings", () => {
  it("keeps a half-typed form of address when Tailscale comes or goes", async () => {
    serve({ "/v1/me": { personality: "composed", address: "sir", discord_linked: false } });
    const { rerender } = render(<Settings me={{ ...owner, away: false }} />);
    const box = await screen.findByLabelText("Call me");
    await vi.waitFor(() => expect(box).toHaveValue("sir"));
    await userEvent.type(box, "rah");
    rerender(<Settings me={{ ...owner, away: true }} />);
    await act(() => new Promise((done) => setTimeout(done, 20)));
    expect(box).toHaveValue("sirrah");
  });

  it("asks again on a Tailscale flip if the first read failed, so Save can't overwrite with blanks", async () => {
    serve({}); // /v1/me answers 404
    const { rerender } = render(<Settings me={{ ...owner, away: false }} />);
    await screen.findByText("Something went wrong on the server. Please try again.", { selector: ".notice" });
    serve({ "/v1/me": { personality: "composed", address: "sir", discord_linked: false } });
    rerender(<Settings me={{ ...owner, away: true }} />);
    await vi.waitFor(() => expect(screen.getByLabelText("Call me")).toHaveValue("sir"));
  });

  it("names notices, phones and routines in words", async () => {
    serve({
      "/v1/notices/settings": [{ kind: "night_before", channel: "phone" }],
      "/v1/devices": [{ id: "d", person: "Arnav", platform: "android", status: "active", yours: true }],
      "/v1/routines": [{ name: "bedtime", enabled: false }],
      "/v1/location/shares": { shared_with: [], could_share_with: [] },
      "/v1/location/people": [],
    });
    render(<Settings me={owner} />);
    expect(await screen.findByLabelText("Night before channel")).toBeInTheDocument();
    expect(await screen.findByText("Android")).toBeInTheDocument();
    expect(await screen.findByLabelText("Bedtime")).toBeInTheDocument();
    expect(screen.queryByText(/ANDROID|night_before|^bedtime/)).toBeNull();
  });
});

describe("Toasts", () => {
  it("draws each notice as a card with a close button where one was offered before", () => {
    render(<Toasts me={owner} />);
    act(() => push({ type: "timer.done", reminder_id: "t", text: "Pasta" }));
    act(() => push({ type: "reminder.due", reminder_id: "r", text: "Bins" }));
    const aside = screen.getByRole("complementary", { name: "Reminders and notices" });
    expect(aside.querySelectorAll(".toast")).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Dismiss" })).toHaveLength(1);
    expect(screen.getByRole("button", { name: "Snooze" })).toBeInTheDocument();
  });
});

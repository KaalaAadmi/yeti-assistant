import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import type { Done, components } from "@yeti/api-client";
import { Chat } from "./Chat";

vi.mock("./Requests", () => ({ Requests: () => null }));

const done = (over: Partial<Done> = {}): Done => ({ turn_id: "t", conversation_id: "c1", data_class: "public", demo: false, status: "ok", cut_off: false, spoken: null, sources: [], ...over });
const reply = (text: string, d: Done) =>
  new Response(`event: text\ndata: ${JSON.stringify({ text })}\n\nevent: done\ndata: ${JSON.stringify(d)}\n\n`, { headers: { "Content-Type": "text/event-stream" } });

let sent: { message: string; conversation_id: string | null }[];

beforeEach(() => {
  sent = [];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { pathname } = new URL(request.url);
    if (pathname === "/v1/conversations") return new Response("[]", { headers: { "Content-Type": "application/json" } });
    if (pathname === "/v1/chat") {
      sent.push(JSON.parse(await request.clone().text()));
      return sent.length === 1 ? reply("The first half", done({ cut_off: true })) : reply(" and the rest.", done());
    }
    return new Response("{}", { status: 404 });
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

test("a cut-off reply keeps its text, says Cut off, and Continue asks for the rest in the same conversation", async () => {
  // Mutation: ignore cut_off and no Continue button appears.
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  await userEvent.type(await screen.findByLabelText("Message"), "tell me everything");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText(/The first half/)).toBeInTheDocument();
  expect(screen.getByText("Cut off")).toBeInTheDocument();
  expect(screen.queryByText("That didn't work")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Continue" }));
  expect(await screen.findByText(/and the rest\./)).toBeInTheDocument();
  expect(sent[1]).toEqual({ message: "Continue", conversation_id: "c1" });
  await waitFor(() => expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument());
});

test("a whole reply has no Cut off and no Continue", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL((input instanceof Request ? input : new Request(input, init)).url);
    if (pathname === "/v1/conversations") return new Response("[]", { headers: { "Content-Type": "application/json" } });
    return reply("All of it", done());
  });
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  await userEvent.type(await screen.findByLabelText("Message"), "hi");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText(/All of it/)).toBeInTheDocument();
  expect(screen.queryByText("Cut off")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Continue" })).not.toBeInTheDocument();
});

test("an empty chat greets the person by name and offers five suggestions", async () => {
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(/^(Morning|Afternoon|Evening), Arnav/);
  expect(screen.getAllByRole("button").filter((b) => b.closest(".chips"))).toHaveLength(5);
});

test("tapping a suggestion sends it and the greeting goes away", async () => {
  // Mutation: make the chip only fill the box and nothing is sent.
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  await userEvent.click(await screen.findByRole("button", { name: "Lights off downstairs" }));
  await waitFor(() => expect(sent[0]).toEqual({ message: "Lights off downstairs", conversation_id: null }));
  expect(await screen.findByText(/The first half/)).toBeInTheDocument();
  expect(screen.queryByRole("heading", { level: 1 })).not.toBeInTheDocument();
});

const SOURCE = { title: "Luas service updates", url: "https://example.com/luas" } satisfies components["schemas"]["Source"];

test("a web answer shows its sources as chips and its links open in the browser", async () => {
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const { pathname } = new URL((input instanceof Request ? input : new Request(input, init)).url);
    if (pathname === "/v1/conversations") return new Response("[]", { headers: { "Content-Type": "application/json" } });
    return reply("See https://example.com/luas. Not javascript:alert(1)", done({ sources: [SOURCE] }));
  });
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} />);
  await userEvent.type(await screen.findByLabelText("Message"), "luas?");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  const chip = await screen.findByRole("link", { name: "Luas service updates" });
  const inText = screen.getByRole("link", { name: "https://example.com/luas" });
  for (const a of [chip, inText]) {
    expect(a).toHaveAttribute("href", "https://example.com/luas");
    expect(a).toHaveAttribute("target", "_blank");
    expect(a).toHaveAttribute("rel", "noopener noreferrer");
  }
  expect(screen.getAllByRole("link")).toHaveLength(2);
});

test("the greeting is the house's time of day, not the device's", async () => {
  vi.stubEnv("TZ", "Asia/Kolkata");
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-06-14T08:00:00Z")); // 09:00 in Dublin, 13:30 in Kolkata
  render(<Chat me={{ role: "owner", name: "Arnav" }} />);
  expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(/^Morning, Arnav/);
  vi.useRealTimers();
  vi.unstubAllEnvs();
});

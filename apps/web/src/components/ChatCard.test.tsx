import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Chat } from "./Chat";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

vi.mock("./Requests", () => ({ Requests: () => null }));
vi.mock("@/passkey", () => ({ signWithPasskey: async () => ({ id: "signed" }) }));

const definition: S["RoutineDef"] = { name: "Wind down", trigger: { type: "time", at: "22:30", offset_minutes: 0, minutes_before: 0 }, days: "every", steps: [{ device: "Bedroom Lamp", action: "off" }], only_if_home: false };
const card: S["RoutineCard"] = { kind: "routine", approval_id: "a1", routine_id: "r1", mine: true, approver: "Arnav", summary: "Routine for Arnav: “Wind down”, every day at 22:30: Bedroom Lamp off.", definition, expires_at: "2999-12-22T22:00:00Z" };
const done: S["ChatDone"] = { turn_id: "t", conversation_id: "c1", data_class: "public", demo: false, status: "ok", cut_off: false, spoken: null, sources: [] };

let events: [string, object][];
let decided: object;
let sent: { path: string; body: unknown }[];
const json = (body: Body) => new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });

beforeEach(() => {
  sent = [];
  decided = { approval: { status: "approved", outcome: "ran", result: "Saved the routine “Wind down”." }, ran: true };
  events = [["notice", { text: "The approval for “x” expired, so I didn't do it." }], ["text", { text: "Here it is." }], ["card", card], ["done", done]];
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const { pathname } = new URL(request.url);
    const body = await request.clone().text();
    if (pathname === "/v1/conversations") return json([]);
    if (pathname === "/v1/chat") return new Response(events.map(([n, d]) => `event: ${n}\ndata: ${JSON.stringify(d)}\n\n`).join(""));
    if (request.method === "POST") sent.push({ path: pathname, body: JSON.parse(body) });
    if (pathname.endsWith("/challenge")) return json({ challenge: "x" });
    return json(decided);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function ask(onEdit = () => {}) {
  render(<Chat me={{ id: "1", name: "Arnav", role: "owner" } as never} onEdit={onEdit} />);
  await userEvent.type(await screen.findByLabelText("Message"), "do that every night");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await screen.findByText("Here it is.");
}

test("the card shows what will be saved, and Save signs that approval", async () => {
  await ask();
  expect(screen.getByText(card.summary)).toBeInTheDocument();
  expect(screen.getByText(/approval for “x” expired/)).toBeInTheDocument();
  expect(screen.getByText("Here it is.")).not.toHaveTextContent("expired");
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("Saved the routine “Wind down”.")).toBeInTheDocument();
  expect(sent).toEqual([{ path: "/v1/approvals/a1/decision", body: { decision: "approve", proof: { kind: "passkey", credential: { id: "signed" } } } }]);
  expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
});

test("Edit hands the editor the card's routine", async () => {
  const onEdit = vi.fn();
  await ask(onEdit);
  await userEvent.click(screen.getByRole("button", { name: "Edit" }));
  expect(onEdit).toHaveBeenCalledWith({ id: "r1", unsaved: true, definition });
});

test("a routine someone else must approve has no Save", async () => {
  events = [["text", { text: "Here it is." }], ["card", { ...card, mine: false, approver: "Priya" }], ["done", done]];
  await ask();
  expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  expect(screen.getByText(/Waiting for Priya/)).toBeInTheDocument();
});

test.each(["rejected", "expired"])("a card that was %s does not say it saved", async (status) => {
  decided = { approval: { status, outcome: null, result: null }, ran: false };
  await ask();
  await userEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("This was replaced or has expired.")).toBeInTheDocument();
  expect(screen.queryByText("Saved.")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
});

test("a lapsed card offers no Save", async () => {
  events = [["text", { text: "Here it is." }], ["card", { ...card, expires_at: "2020-01-01T00:00:00Z" }], ["done", done]];
  await ask();
  expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
  expect(screen.getByText("This has expired. Ask again, or edit it.")).toBeInTheDocument();
});

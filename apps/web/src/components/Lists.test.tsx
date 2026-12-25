import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Lists } from "./Lists";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const LISTS: S["ListOut"][] = [
  { id: "l1", name: "Shopping", shared: true, place: "Tesco Rialto", items: [{ id: "i1", text: "Coffee beans", done: true }, { id: "i2", text: "Oat milk", done: false }] },
  { id: "l2", name: "Weekend jobs", shared: false, items: [] },
];
let deleteBody: S["Deleted"];

beforeEach(() => {
  deleteBody = { deleted: true, waiting_approval: false };
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = input instanceof Request ? input : new Request(input, init);
    const json = (b: Body) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
    return r.method === "DELETE" ? json(deleteBody) : json(LISTS);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { role: "flatmate", name: "Marco" };

test("each list is a card that says who can see it, with ticked items below the open ones", async () => {
  render(<Lists me={me} />);
  const shopping = (await screen.findByRole("heading", { name: /Shopping/ })).closest(".card") as HTMLElement;
  expect(within(shopping).getByText(/Shared with the house/)).toBeInTheDocument();
  expect(within(shopping).getByText("Reminds you at Tesco Rialto")).toBeInTheDocument();
  expect(within(screen.getByRole("heading", { name: /Weekend jobs/ }).closest(".card") as HTMLElement).getByText(/Only you/)).toBeInTheDocument();
  expect(within(shopping).getAllByRole("checkbox").map((c) => (c as HTMLInputElement).checked)).toEqual([false, true]);
  expect(within(shopping).getAllByRole("listitem")[0]).toHaveTextContent("Oat milk");
});

test("deleting from a shared list says it asked for approval", async () => {
  deleteBody = { deleted: false, waiting_approval: true };
  render(<Lists me={me} />);
  await userEvent.click(await screen.findByRole("button", { name: "Delete Oat milk" }));
  await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Asked for approval"));
});

import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Notes } from "./Notes";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const at = { created_at: "2030-01-01T00:00:00Z", updated_at: "2030-01-02T00:00:00Z", can_delete: true };
const NOTES: S["NoteOut"][] = [
  { ...at, id: "a", title: "Gift ideas", body: "Linocut workshop\nWatch strap", scope: "personal", mine: true },
  { ...at, id: "b", title: "Bin days", body: "Tuesday", scope: "shared", mine: false, can_delete: false },
  { ...at, id: "d", title: "Wifi", body: "On the fridge", scope: "shared", mine: false }, // someone else's, which core lets you delete
  { ...at, id: "c", title: null, body: "Call the plumber\nabout the tap", scope: "personal", mine: true },
];

beforeEach(() => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify(NOTES), { status: 200, headers: { "Content-Type": "application/json" } }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { role: "owner", name: "Arnav" };

test("notes are listed under Personal and Shared house, and picking one opens it", async () => {
  render(<Notes me={me} />);
  await screen.findByText("Gift ideas");
  expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Personal", "Shared house"]);
  await userEvent.click(screen.getByRole("button", { name: /^Gift ideas/ }));
  expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Gift ideas");
  expect(screen.getByText(/Watch strap/)).toBeInTheDocument();
  expect(screen.getByText("Personal", { selector: ".chip" })).toBeInTheDocument();
});

test("a note with no title opens with its first line as the title and the rest below", async () => {
  render(<Notes me={me} />);
  await userEvent.click(await screen.findByRole("button", { name: /^Call the plumber/ }));
  expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent("Call the plumber");
  expect(screen.getByText("about the tap")).toBeInTheDocument();
});

test("search narrows the list, and delete is offered where core says you may", async () => {
  render(<Notes me={me} />);
  await screen.findByText("Bin days");
  expect(screen.queryByRole("button", { name: "Delete note Bin days" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Delete note Wifi" })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Search notes"), "bin");
  expect(screen.queryByText("Gift ideas")).not.toBeInTheDocument();
  expect(within(screen.getByText("Bin days").closest(".note-row") as HTMLElement).getByText(/Shared/)).toBeInTheDocument();
});

test("your own note can be edited, title and all", async () => {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (input: Request) => {
    if (input.method !== "GET") sent.push([input.method, new URL(input.url).pathname, await input.clone().json()]);
    return new Response(JSON.stringify(input.method === "GET" ? NOTES : NOTES[0]), { headers: { "Content-Type": "application/json" } });
  });
  render(<Notes me={me} />);
  await userEvent.click(await screen.findByRole("button", { name: /^Gift ideas/ }));
  await userEvent.click(screen.getByRole("button", { name: "Edit" }));
  await userEvent.clear(screen.getByLabelText("Title"));
  await userEvent.type(screen.getByLabelText("Title"), "Presents");
  await userEvent.click(screen.getByRole("button", { name: "Save note" }));
  expect(sent).toEqual([["PATCH", "/v1/notes/a", { title: "Presents", body: "Linocut workshop\nWatch strap", scope: "personal", deleted: false }]]);
});

test("an emptied title is sent as empty, opening another note keeps a new draft, and a deleted note leaves no editor", async () => {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", async (input: Request) => {
    if (input.method !== "GET") sent.push(await input.clone().json());
    return new Response(JSON.stringify(input.method === "GET" ? NOTES : NOTES[0]), { headers: { "Content-Type": "application/json" } });
  });
  render(<Notes me={me} />);
  await screen.findByText("Gift ideas");
  await userEvent.type(screen.getByLabelText("New note"), "half written");
  await userEvent.click(screen.getByRole("button", { name: /^Gift ideas/ }));
  await userEvent.click(screen.getByRole("button", { name: /New$/ }));
  expect(screen.getByLabelText("New note")).toHaveValue("half written");

  await userEvent.click(screen.getByRole("button", { name: /^Gift ideas/ }));
  await userEvent.click(screen.getByRole("button", { name: "Edit" }));
  await userEvent.clear(screen.getByLabelText("Title"));
  await userEvent.click(screen.getByRole("button", { name: "Save note" }));
  expect(sent.at(-1)).toMatchObject({ title: "" });

  await userEvent.click(screen.getByRole("button", { name: /^Gift ideas/ }));
  await userEvent.click(screen.getByRole("button", { name: "Edit" }));
  await userEvent.click(screen.getByRole("button", { name: "Delete note Gift ideas" }));
  expect(screen.queryByRole("button", { name: "Save note" })).not.toBeInTheDocument();
});

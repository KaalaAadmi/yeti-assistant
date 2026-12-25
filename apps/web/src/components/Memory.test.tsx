import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach } from "vitest";

import { Memory } from "./Memory";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const FACTS: S["MemoryOut"][] = [
  { id: "1", text: "Prefers the Luas", data_class: "personal", source: "Morning plans", source_at: "2030-12-03" },
  { id: "2", text: "Resting heart rate under 60", data_class: "private", source: null, source_at: null },
  { id: "3", text: "Priya's birthday is 14 March", data_class: "personal", source: null, source_at: null },
];

beforeEach(() => {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify(FACTS), { status: 200, headers: { "Content-Type": "application/json" } }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const me = { role: "owner", name: "Arnav" };

test("the tabs count the facts by kind and filter the list", async () => {
  render(<Memory me={me} />);
  await screen.findByText("Prefers the Luas");
  expect(screen.getByRole("tab", { name: "All · 3" })).toHaveAttribute("aria-selected", "true");
  expect(screen.getByRole("tab", { name: "Personal · 2" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("tab", { name: "Private · 1" }));
  expect(screen.getByText("Resting heart rate under 60")).toBeInTheDocument();
  expect(screen.queryByText("Prefers the Luas")).not.toBeInTheDocument();
});

test("a private fact is marked Private, and a source shows as From and the date", async () => {
  render(<Memory me={me} />);
  const luas = (await screen.findByText("Prefers the Luas")).closest(".row") as HTMLElement;
  expect(luas).not.toHaveClass("private");
  expect(luas).toHaveTextContent("From “Morning plans” · 3 Dec");
  const heart = screen.getByText("Resting heart rate under 60").closest(".row") as HTMLElement;
  expect(heart).toHaveClass("private");
  expect(heart).toHaveTextContent("Private");
});

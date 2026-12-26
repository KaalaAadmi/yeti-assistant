import type { Body } from "@yeti/api-client";
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi, onTestFinished } from "vitest";

import { Media } from "./Media";
import type { components } from "@yeti/api-client";

type S = components["schemas"];

const DUNE: S["MediaResult"][] = [
  { kind: "movie", ref: "movie:438631", title: "Dune", year: 2021, overview: "Arrakis.", image: "", in_library: false, display: "Dune (2021)" },
  { kind: "movie", ref: "movie:841", title: "Dune", year: 1984, overview: "Lynch.", image: "", in_library: true, display: "Dune (1984)" },
];
const BOOK: S["MediaResult"][] = [{ kind: "book", ref: "book:dune", title: "Dune", year: 1965, overview: "", image: "", in_library: false, display: "Dune (1965)" }];
const SPACE: S["MediaSpace"] = {
  total_bytes: 1e12, used_bytes: 5e10, free_bytes: 9.5e11, fake: true,
  people: [{ requested_by_name: "Priya", items: 1, bytes: 8e9 }],
  delete_first: [
    { id: 1, kind: "movie", title: "Inception", year: 2010, status: "available", is_owner: false, size_bytes: 8e9 },
    { id: 3, kind: "series", title: "Severance", year: 2022, status: "available", is_owner: true, size_bytes: 4e10 },
  ],
};

type Call = { url: string; method: string; body?: any };
let calls: Call[];
let results: S["MediaResult"][];

function respond(request: Request) {
  const json = (body: Body, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  const { pathname } = new URL(request.url);
  if (pathname === "/v1/media/search") return json({ results } satisfies S["MediaSearch"]);
  if (pathname === "/v1/media/requests" && request.method === "POST") return json({ request: { id: 9, kind: "movie", title: "Dune", status: "requested" }, fake: true } satisfies S["MediaRequested"], 201);
  if (pathname === "/v1/media/requests") return json({ requests: [
    { id: 9, kind: "movie", title: "The Matrix", year: 1999, status: "requested" },
    { id: 10, kind: "series", title: "Arcane", year: 2021, status: "processing" },
    { id: 11, kind: "movie", title: "Inception", year: 2010, status: "available" },
  ], fake: true } satisfies S["MediaRequests"]);
  if (pathname === "/v1/media/downloads") return json({ downloads: [{ app: "sonarr", title: "Arcane", progress: 42, eta: "00:12:30" }], fake: true } satisfies S["MediaDownloads"]);
  if (pathname === "/v1/media/space") return json(SPACE);
  if (pathname === "/v1/media/poster") return new Response("png", { headers: { "Content-Type": "image/png" } });
  return json({}, 404);
}

beforeEach(() => {
  calls = [];
  results = DUNE;
  vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const text = await request.clone().text();
    calls.push({ url: new URL(request.url).pathname, method: request.method, body: text ? JSON.parse(text) : undefined });
    return respond(request);
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const priya = { name: "Priya", role: "partner" };
const arnav = { name: "Arnav", role: "owner" };

async function search(text: string) {
  await userEvent.type(screen.getByLabelText("Search"), text);
  await userEvent.click(screen.getByRole("button", { name: "Search" }));
}

describe("Media", () => {
  it("shows my requests and the downloads", async () => {
    render(<Media me={priya} />);
    expect(await screen.findByText("The Matrix")).toBeInTheDocument();
    expect(await screen.findByText(/Arcane: 42%/)).toBeInTheDocument();
  });

  it("puts a status chip on each request card", async () => {
    render(<Media me={priya} />);
    const card = async (title: string) => (await screen.findByRole("heading", { name: title, level: 3 })).closest(".media-card") as HTMLElement;
    expect(within(await card("The Matrix")).getByText("Requested")).toBeInTheDocument();
    expect(within(await card("Arcane")).getByText("Downloading 42%")).toBeInTheDocument();
    expect(within(await card("Inception")).getByText("Available")).toBeInTheDocument();
  });

  it("searches, requests a film and says so", async () => {
    render(<Media me={priya} />);
    await search("dune");
    await userEvent.click(await screen.findByRole("button", { name: "Request Dune (2021)" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ kind: "movie", ref: "movie:438631", query: "dune" }));
    expect(await screen.findByText("Requested Dune (2021).")).toBeInTheDocument();
  });

  it("does not offer a request for something already requested", async () => {
    render(<Media me={priya} />);
    await search("dune");
    await screen.findByText("Dune (1984)");
    expect(screen.queryByRole("button", { name: "Request Dune (1984)" })).not.toBeInTheDocument();
    expect(screen.getByText("Already requested")).toBeInTheDocument();
  });

  it("asks ebook or audiobook before it requests a book", async () => {
    results = BOOK;
    render(<Media me={priya} />);
    await userEvent.selectOptions(screen.getByLabelText("Kind"), "book");
    await search("dune");
    await userEvent.click(await screen.findByRole("button", { name: "Request Dune (1965)" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    expect(screen.getByText(/Ebook or audiobook\?/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Audiobook" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body.format).toBe("audiobook"));
  });

  it.each([
    [1e11, false],
    [9.9e10, true],
  ])("warns of low space below a tenth free, %d bytes free of 1 TB: %s", async (free, warns) => {
    const was = { free: SPACE.free_bytes, used: SPACE.used_bytes };
    onTestFinished(() => void Object.assign(SPACE, { free_bytes: was.free, used_bytes: was.used }));
    Object.assign(SPACE, { free_bytes: free, used_bytes: 1e12 - free });
    render(<Media me={arnav} />);
    await screen.findByLabelText("Space");
    expect(screen.queryByText(/Running low on space: \d+ GB used, \d+ GB free\./) !== null).toBe(warns);
  });

  it("shows the space report to Arnav only", async () => {
    const { unmount } = render(<Media me={arnav} />);
    expect(await screen.findByLabelText("Space")).toBeInTheDocument();
    expect(screen.getByText("Inception (8 GB)")).toBeInTheDocument();
    expect(screen.queryByText(/Severance \(/)).not.toBeInTheDocument(); // his own are not "delete first"
    unmount();
    calls = [];
    render(<Media me={priya} />);
    await screen.findByText("The Matrix");
    expect(screen.queryByLabelText("Space")).not.toBeInTheDocument();
    expect(calls.some((c) => c.url === "/v1/media/space")).toBe(false);
  });
});

it("shows a poster that core fetched, never the address a result names", async () => {
  results = [{ ...DUNE[0], image: "https://image.tmdb.org/t/p/w500/dune.jpg" }];
  const had = [URL.createObjectURL, URL.revokeObjectURL] as const;
  URL.createObjectURL = () => "blob:poster";
  URL.revokeObjectURL = () => {};
  onTestFinished(() => void ([URL.createObjectURL, URL.revokeObjectURL] = had));
  render(<Media me={priya} />);
  await search("dune");
  expect(await screen.findByRole("img", { name: "Poster for Dune (2021)" })).toHaveAttribute("src", "blob:poster");
  expect(calls.map((c) => c.url)).toContain("/v1/media/poster");
});

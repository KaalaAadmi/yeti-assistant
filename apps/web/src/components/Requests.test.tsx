import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach } from "vitest";

import { type LiveEvent, type Requests, applyEvent, watchEvents } from "@/api/events";

import { Requests as RequestList } from "./Requests";

const request = (turn_id: string, status: string, outcome: string | null = null) =>
  ({ type: "request.status", turn_id, status, outcome }) as LiveEvent;
const agent = (turn_id: string, run_id: string, status: string, parent: string | null = null) =>
  ({ type: "agent.status", turn_id, run_id, parent_run_id: parent, task: `task ${run_id}`, role: "yeti-fast", model: null, status }) as LiveEvent;

class FakeSocket {
  static all: FakeSocket[] = [];
  onmessage: ((m: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeSocket.all.push(this);
  }
  send(...events: object[]) {
    for (const e of events) this.onmessage?.({ data: JSON.stringify(e) });
  }
  drop() {
    this.onclose?.();
  }
  close() {
    this.closed = true;
  }
}

let tickets: number;
const fetchImpl = (async () => {
  tickets += 1;
  return new Response(JSON.stringify({ ticket: `tk${tickets}` }), { status: 200 });
}) as typeof fetch;
const open = (url: string) => new FakeSocket(url) as unknown as WebSocket;
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

beforeEach(() => {
  FakeSocket.all = [];
  tickets = 0;
});
afterEach(cleanup);

test("the reducer follows a request through its states and keeps agents by run", () => {
  let s: Requests = {};
  for (const e of [request("t1", "thinking"), agent("t1", "a", "thinking"), agent("t1", "a", "writing"), request("t1", "done", "ok")])
    s = applyEvent(s, e);
  expect(s.t1.status).toBe("done");
  expect(s.t1.outcome).toBe("ok");
  expect(s.t1.agents).toHaveLength(1);
  expect(s.t1.agents[0].status).toBe("writing");
});

test("ready drops unfinished requests, because snapshots send them again", () => {
  let s: Requests = {};
  s = applyEvent(s, request("t1", "thinking"));
  s = applyEvent(s, request("t2", "done", "ok"));
  s = applyEvent(s, { type: "ready" });
  expect(Object.keys(s)).toEqual(["t2"]);
});

test("a dropped socket reconnects with a fresh ticket and the growing backoff", async () => {
  const waits: number[] = [];
  const stop = watchEvents("owner", () => {}, { fetchImpl, open, backoff: (n) => (waits.push(n), 0) });
  await settle();
  expect(FakeSocket.all[0].url).toBe("ws://127.0.0.1:8000/v1/events?ticket=tk1");
  FakeSocket.all[0].drop();
  await settle();
  FakeSocket.all[1].drop();
  await settle();
  expect(FakeSocket.all.map((s) => s.url.split("=")[1])).toEqual(["tk1", "tk2", "tk3"]);
  expect(waits).toEqual([0, 1]);
  stop();
  FakeSocket.all[2].drop();
  await settle();
  expect(FakeSocket.all).toHaveLength(3);
  expect(FakeSocket.all[2].closed).toBe(true);
});

test("one orb per request and one row per sub-agent, updating live", async () => {
  vi.stubGlobal("fetch", fetchImpl);
  vi.stubGlobal("WebSocket", FakeSocket);
  render(<RequestList role="owner" lingerMs={50} />);
  await settle();
  const socket = FakeSocket.all[0];
  act(() =>
    socket.send(
      { type: "ready" },
      request("t1", "searching"),
      agent("t1", "main", "searching"),
      agent("t1", "sub", "using_tools", "main"),
      request("t2", "thinking"),
    ),
  );
  expect(screen.getAllByTestId("request")).toHaveLength(2);
  expect(screen.getAllByTestId("agent")).toHaveLength(1);
  expect(screen.getByText(/task sub/)).toHaveTextContent("Using tools");
  act(() => socket.send(request("t1", "done", "awaiting_approval")));
  expect(screen.getByText("Waiting for your approval")).toBeInTheDocument();
  await act(async () => { await new Promise((r) => setTimeout(r, 80)); });
  expect(screen.getAllByTestId("request")).toHaveLength(1);
  vi.unstubAllGlobals();
});

// WS /v1/events: one stream per signed-in person, carrying only their own events.
//   {"type": "ready"}            subscribed; the running requests follow as snapshots
//   {"type": "request.status", turn_id, conversation_id, channel, status, outcome, snapshot?}
//   {"type": "agent.status", turn_id, run_id, parent_run_id, task, role, model, data_class, status}
//   {"type": "approval.created" | "approval.decided", approval_id, turn_id, ...}
//   {"type": "reminder.due", reminder_id, text, status}   a reminder went off
//   {"type": "timer.done", reminder_id, text, status}     a timer finished (text is its label)
//   {"type": "reminder.requested", reminder_id, from}     someone asks you to accept a reminder
//   {"type": "media.available", request_id, kind, title}  a media request you made is ready
//   {"type": "link.requested", request_id, discord_name, expires_at}  someone asks to link a Discord account to you
//   {"type": "routine.notice", kind, day, text, buttons: [{label, value}]}  a morning or evening notice
// Other event types (owner-only ones) are ignored here. POST /v1/chat is unchanged.
// It closes with 4402 when the token that bought it expires.
// A socket can't send our sign-in header, so a one-use ticket from an authenticated POST opens it.

export type Status =
  | "queued"
  | "thinking"
  | "searching"
  | "using_tools"
  | "waiting_approval"
  | "writing"
  | "done"
  | "failed";

export type Agent = {
  run_id: string;
  parent_run_id: string | null;
  task: string;
  role: string;
  model: string | null;
  status: Status;
};

export type Request = {
  turn_id: string;
  status: Status;
  outcome: string | null;
  agents: Agent[];
};

export type Requests = Record<string, Request>;

export type LiveEvent =
  | { type: "ready" }
  | { type: "request.status"; turn_id: string; status: Status; outcome: string | null }
  | ({ type: "agent.status"; turn_id: string } & Agent)
  | { type: "approval.created"; approval_id: string; summary: string }
  | { type: "approval.decided"; approval_id: string }
  | { type: "reminder.due"; reminder_id: string; text: string }
  | { type: "timer.done"; reminder_id: string; text: string }
  | { type: "reminder.requested"; reminder_id: string; from: string }
  | { type: "media.available"; request_id: number; kind: string; title: string }
  | { type: "link.requested"; request_id: string; discord_name: string; expires_at: string }
  | { type: "routine.notice"; kind: string; day: string; text: string; buttons: { label: string; value: "office" | "home" | "off" }[] };

const NOT_REQUESTS = ["approval.created", "approval.decided", "reminder.due", "timer.done", "reminder.requested", "media.available", "link.requested", "routine.notice"];

const blank = (turn_id: string): Request => ({ turn_id, status: "queued", outcome: null, agents: [] });

/** Folds one event into the running requests. `ready` drops unfinished ones: snapshots re-send them. */
export function applyEvent(state: Requests, event: LiveEvent): Requests {
  if (event.type === "ready") {
    return Object.fromEntries(Object.entries(state).filter(([, r]) => isOver(r.status)));
  }
  if (NOT_REQUESTS.includes(event.type)) return state;
  if (!("turn_id" in event)) return state;
  const old = state[event.turn_id] ?? blank(event.turn_id);
  if (event.type === "request.status") {
    return { ...state, [event.turn_id]: { ...old, status: event.status, outcome: event.outcome } };
  }
  const { type: _type, turn_id: _turn, ...agent } = event;
  const agents = old.agents.some((a) => a.run_id === agent.run_id)
    ? old.agents.map((a) => (a.run_id === agent.run_id ? agent : a))
    : [...old.agents, agent];
  return { ...state, [event.turn_id]: { ...old, agents } };
}

export const WORDS: Record<Status, string> = {
  queued: "Waiting its turn",
  thinking: "Thinking",
  searching: "Searching",
  using_tools: "Using tools",
  waiting_approval: "Waiting for your approval",
  writing: "Writing",
  done: "Done",
  failed: "That didn't work",
};

/** A request that finished by asking for approval still reads as waiting. */
export function label(r: Request): string {
  return r.status === "done" && r.outcome === "awaiting_approval" ? WORDS.waiting_approval : WORDS[r.status];
}

export const isOver = (status: Status) => status === "done" || status === "failed";

export type Deps = {
  baseUrl: string;
  fetchImpl?: typeof fetch;
  open?: (url: string) => WebSocket;
  backoff?: (attempt: number) => number;
  /** Called each time a connection attempt fails or the socket drops. */
  onOffline?: () => void;
};

/** Keeps a socket open, asking for a fresh ticket each time, until the returned function is called. */
export function watchEvents(devUser: string, onEvent: (e: LiveEvent) => void, deps: Deps): () => void {
  const {
    baseUrl,
    fetchImpl = fetch,
    open = (url) => new WebSocket(url),
    backoff = (n) => Math.min(5_000, 1000 * 2 ** n), // short: a restarted core should be picked up fast
    onOffline,
  } = deps;
  let stopped = false;
  let attempt = 0;
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;

  const retry = () => {
    if (stopped) return;
    onOffline?.();
    timer = setTimeout(() => void connect(), backoff(attempt++));
  };

  async function connect() {
    try {
      const response = await fetchImpl(`${baseUrl}/v1/events/ticket`, {
        method: "POST",
        headers: { "X-Dev-User": devUser },
      });
      if (!response.ok) return retry();
      const { ticket } = (await response.json()) as { ticket: string };
      if (stopped) return;
      socket = open(`${baseUrl.replace(/^http/, "ws")}/v1/events?ticket=${ticket}`);
    } catch {
      return retry();
    }
    socket.onmessage = (m) => {
      const event = JSON.parse(m.data) as LiveEvent;
      if (event.type === "ready") attempt = 0;
      if (["ready", "request.status", "agent.status", ...NOT_REQUESTS].includes(event.type)) onEvent(event);
    };
    socket.onclose = (closed) => {
      // 4402: the sign-in behind the socket ran out. Not offline: come straight back with a new one.
      if (closed?.code !== 4402) return retry();
      if (!stopped) timer = setTimeout(() => void connect(), backoff(attempt++));
    };
  }

  void connect();
  return () => {
    stopped = true;
    clearTimeout(timer);
    socket?.close();
  };
}

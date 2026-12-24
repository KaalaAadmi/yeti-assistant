import { render, screen } from "@testing-library/react-native";
import { applyEvent, type Requests } from "@yeti/api-client";

import { StatusCard } from "../src/StatusCard";

test("each step of a request is a row under its orb, from the live events core sends", async () => {
  const step = { type: "agent.status", turn_id: "t1", parent_run_id: null, role: "yeti-fast", model: null, data_class: "public" } as const;
  let requests: Requests = applyEvent({}, { type: "request.status", turn_id: "t1", status: "using_tools", outcome: null });
  requests = applyEvent(requests, { ...step, run_id: "a", task: "Search the web", status: "done" });
  requests = applyEvent(requests, { ...step, run_id: "b", task: "Read the page", status: "searching" });
  await render(<StatusCard request={requests.t1} />);
  expect(screen.getByText("Search the web")).toBeTruthy();
  expect(screen.getByText("Read the page")).toBeTruthy();
});

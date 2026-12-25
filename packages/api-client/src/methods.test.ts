import { expect, it } from "vitest";

import { hasMethod, isLastMethod } from "./methods";

const phone = (id: string, status = "active", yours = true) => ({ id, status, yours });

it("knows the last active way to approve, counting only your own", () => {
  const theirs = phone("t", "active", false);
  expect(isLastMethod("a", [phone("a"), theirs], [])).toBe(true);
  expect(isLastMethod("a", [phone("a")], [{ id: "k", status: "active" }])).toBe(false);
  expect(isLastMethod("a", [phone("a"), phone("b", "pending")], [])).toBe(true);
  expect(isLastMethod("b", [phone("a"), phone("b", "pending")], [])).toBe(false);
  expect(isLastMethod("t", [theirs], [])).toBe(false);
  expect([hasMethod([theirs], []), hasMethod([], [{ id: "k", status: "active" }])]).toEqual([false, true]);
});

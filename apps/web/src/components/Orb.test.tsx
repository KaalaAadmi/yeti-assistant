import { readFileSync } from "node:fs";
import { render, screen } from "@testing-library/react";

import { Orb } from "./Orb";

const css = readFileSync("src/app/globals.css", "utf8");
const STATES = ["idle", "thinking", "tools", "writing", "waiting", "done", "failed", "private"] as const;

test("each state has a rule in the stylesheet that reads its token colours", () => {
  for (const s of STATES) {
    const rule = css.match(new RegExp(`\\.o-${s}\\s*\\{([^}]*)\\}`))?.[1] ?? "";
    expect(rule, s).toContain(`var(--orb-${s}-a)`);
    expect(rule, s).toContain(`var(--orb-${s}-glow)`);
  }
});

test("a labelled orb is an image, an unlabelled one is hidden from screen readers", () => {
  const { rerender, container } = render(<Orb state="thinking" label="Thinking" />);
  expect(screen.getByRole("img", { name: "Thinking" })).toHaveClass("orb", "o-thinking");
  rerender(<Orb state="done" />);
  expect(container.firstElementChild).toHaveAttribute("aria-hidden", "true");
});

test("reduced motion stops every animation", () => {
  expect(css).toMatch(/prefers-reduced-motion: reduce\)\s*\{[^}]*animation: none !important/);
});

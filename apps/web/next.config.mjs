import { fileURLToPath } from "node:url";

// The shared packages live outside apps/web, so the bundler's root is the repo root.
const root = fileURLToPath(new URL("../..", import.meta.url));

/** @type {import('next').NextConfig} */
export default {
  output: "standalone",
  transpilePackages: ["@yeti/api-client", "@yeti/design-tokens"],
  turbopack: { root },
  outputFileTracingRoot: root,
  devIndicators: false,
  agentRules: false, // next dev must not write AGENTS.md or CLAUDE.md here
};

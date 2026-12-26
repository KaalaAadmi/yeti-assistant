// Arnav off Tailscale: core answers their screens as if they didn't exist, and their reach into other
// people's things is off. Say so, rather than show a failure or a short list.
import type { Me } from "@/session";

export const Shut = () => <p role="status" className="notice">Turn on Tailscale to open this</p>;

export const OnlyYours = ({ me }: { me: Me }) =>
  me.away ? <p role="status" className="notice">Only yours. Turn on Tailscale to see everyone&apos;s.</p> : null;

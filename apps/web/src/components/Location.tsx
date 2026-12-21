"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";

import type { components } from "@yeti/api-client";

type Shares = components["schemas"]["Shares"];
type Seen = components["schemas"]["SharedLocation"];

// Your own say over who sees where you are. Granting is your own request, withdrawing is one tap.
export function Location({ me }: { me: Me }) {
  const [shares, setShares] = useState<Shares | null>(null);
  const [seen, setSeen] = useState<Seen[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const fail = "Something went wrong on the server. Please try again.";

  const load = useCallback(async () => {
    const [a, b] = await Promise.all([api(me.role).GET("/v1/location/shares"), api(me.role).GET("/v1/location/people")]);
    if (!a.data || !b.data) return setNote(fail);
    setShares(a.data);
    setSeen(b.data);
  }, [me.role]);
  useEffect(() => void load(), [load]);

  async function share(viewer_id: string) {
    const { data } = await api(me.role).POST("/v1/location/shares", { body: { viewer_id } });
    setNote(data ? "Shared." : fail);
    void load();
  }
  async function stop(viewer_id: string) {
    const { response } = await api(me.role).DELETE("/v1/location/shares/{viewer_id}", { params: { path: { viewer_id } } });
    setNote(response.ok ? "Stopped. They can't see it now." : fail);
    void load();
  }

  return (
    <div className="card settings">
      <h2>Location sharing</h2>
      <p className="muted">Only you decide who sees where you are. Each person is one direction: sharing with someone doesn't share theirs with you.</p>
      {note && <p role="status">{note}</p>}
      <h3>You share with</h3>
      <ul>
        {shares?.shared_with.map((s) => (
          <li key={s.viewer_id}>
            {s.viewer_name}<button onClick={() => void stop(s.viewer_id)} aria-label={`Stop sharing with ${s.viewer_name}`}>Stop</button>
          </li>
        ))}
        {shares?.could_share_with.map((c) => (
          <li key={c.id}>
            {c.display_name}<button onClick={() => void share(c.id)} aria-label={`Share with ${c.display_name}`}>Share</button>
          </li>
        ))}
      </ul>
      <h3>Shared with you</h3>
      {seen.length === 0 && <p className="muted">Nobody has shared their location with you.</p>}
      <ul>
        {seen.map((p) => (
          <li key={p.person_id}>
            {p.person}: {p.zone}
            {p.changes.length > 0 && <span className="muted"> ({p.changes.map((c) => `${c.event} ${c.zone}`).join(", ")} today)</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

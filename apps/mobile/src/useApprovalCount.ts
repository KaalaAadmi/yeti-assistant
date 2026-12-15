import { useEffect, useState } from "react";

import { useLive } from "./live";
import { useSession } from "./session";

/** How many things wait for this person. Refreshes whenever the live stream says approvals changed. */
export function useApprovalCount(): number {
  const { me, api } = useSession();
  const { pulse } = useLive();
  const [n, setN] = useState(0);
  useEffect(() => {
    if (!me || me.role === "guest") return setN(0);
    let live = true;
    void (async () => {
      const [a, l] = await Promise.all([api.GET("/v1/approvals"), api.GET("/v1/discord/link-requests")]).catch(() => [null, null] as const);
      if (!live || !a) return;
      setN((a.data ?? []).filter((r) => r.status === "pending").length + (l?.data?.length ?? 0));
    })();
    return () => {
      live = false;
    };
  }, [me, api, pulse]);
  return n;
}

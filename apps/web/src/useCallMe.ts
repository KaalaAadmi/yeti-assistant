import { useEffect, useState } from "react";

import { api } from "@/api/client";
import type { Me } from "@/session";

/** How YETI addresses this person (PRD, Personality): their "Call me", else their first name. */
export function useCallMe(me: Me): string {
  const [name, setName] = useState(me.name.split(" ")[0]);
  useEffect(() => {
    void api(me.role)
      .GET("/v1/me")
      .then(({ data }) => data && setName(data.address || data.display_name.split(" ")[0]))
      .catch(() => {});
  }, [me.role]);
  return name;
}

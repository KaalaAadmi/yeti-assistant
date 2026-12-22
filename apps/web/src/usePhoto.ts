import { useEffect, useState } from "react";

import { api } from "@/api/client";

/** A wardrobe picture: an item's cut-out or crop, or a set's collage. The route needs the person's
 * sign-in, which an `<img src>` can't send. `version` fetches it again after a new cut-out. */
export function usePhoto(role: string, of: { item: string; kind?: "cutout" | "crop" } | { collage: string }, version = ""): string {
  const [src, setSrc] = useState("");
  const [item, kind, collage] = "item" in of ? [of.item, of.kind ?? "cutout", ""] : ["", "cutout" as const, of.collage];
  useEffect(() => {
    let url = "";
    let gone = false;
    const got = item
      ? api(role).GET("/v1/wardrobe/items/{item_id}/photo", { params: { path: { item_id: item }, query: { kind } }, parseAs: "blob" })
      : api(role).GET("/v1/wardrobe/collages/{file}", { params: { path: { file: collage } }, parseAs: "blob" });
    void got
      .then(({ data, response }) => {
        if (gone || !response.ok || !data) return;
        url = URL.createObjectURL(data as Blob);
        setSrc(url);
      })
      .catch(() => {});
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [role, item, kind, collage, version]);
  return src;
}

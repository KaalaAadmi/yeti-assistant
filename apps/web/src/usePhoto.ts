import { useEffect, useState } from "react";

import { api } from "@/api/client";

/** A picture from core. Its route needs the person's sign-in, which an `<img src>` can't send, so
 * it is fetched and shown as a blob. `key` changes when another picture is wanted. */
function useBlob(key: string, get: () => Promise<{ data?: unknown; response: Response }> | null): string {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let url = "";
    let gone = false;
    void get()
      ?.then(({ data, response }) => {
        if (gone || !response.ok || !data) return;
        url = URL.createObjectURL(data as Blob);
        setSrc(url);
      })
      .catch(() => {});
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps
  return src;
}

/** A wardrobe item's cut-out or crop, or a set's collage. `version` fetches it again after a new
 * cut-out. */
export function usePhoto(role: string, of: { item: string; kind?: "cutout" | "crop" } | { collage: string }, version = ""): string {
  const [item, kind, collage] = "item" in of ? [of.item, of.kind ?? "cutout", ""] : ["", "cutout" as const, of.collage];
  return useBlob(JSON.stringify([role, item, kind, collage, version]), () =>
    item
      ? api(role).GET("/v1/wardrobe/items/{item_id}/photo", { params: { path: { item_id: item }, query: { kind } }, parseAs: "blob" })
      : api(role).GET("/v1/wardrobe/collages/{file}", { params: { path: { file: collage } }, parseAs: "blob" }),
  );
}

/** A search result's poster, which core fetches: the page loads pictures from nowhere else. */
export function usePoster(role: string, url: string): string {
  return useBlob(JSON.stringify([role, url]), () =>
    url ? api(role).GET("/v1/media/poster", { params: { query: { url } }, parseAs: "blob" }) : null,
  );
}

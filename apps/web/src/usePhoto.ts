import { useEffect, useState } from "react";

import { api } from "@/api/client";

/** A wardrobe photo. The route needs the person's sign-in, which an `<img src>` can't send. */
export function usePhoto(role: string, itemId: string): string {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let url = "";
    let gone = false;
    void api(role)
      .GET("/v1/wardrobe/items/{item_id}/photo", { params: { path: { item_id: itemId } }, parseAs: "blob" })
      .then(({ data }) => {
        if (gone || !data) return;
        url = URL.createObjectURL(data as Blob);
        setSrc(url);
      })
      .catch(() => {});
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
    };
  }, [role, itemId]);
  return src;
}

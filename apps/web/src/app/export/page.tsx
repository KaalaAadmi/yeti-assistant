"use client";

import { useEffect, useState } from "react";

import { api } from "@/api/client";
import { session } from "@/api/session";
import { NO_ISSUER, signedIn, startSignIn } from "@/auth";

/** For someone moving out: their own notes and memories, for 7 days. Nothing else of YETI works. */
export default function Export() {
  const [ready, setReady] = useState<boolean | null>(null);
  const [said, setSaid] = useState<string | null>(null);

  useEffect(() => {
    void signedIn().then(setReady, () => setReady(false));
  }, []);

  function out() {
    setReady(false);
    setSaid("Signed out. Sign in again.");
  }

  async function download() {
    setSaid(null);
    try {
      const { data, response } = await api().GET("/v1/export", { parseAs: "blob" });
      if (!response.ok || !data) {
        if (!session.signedIn()) return out();
        return setSaid(response.status === 404 ? "There's nothing to export: you're not moving out." : "Your export isn't available. The 7 days may be over.");
      }
      const url = URL.createObjectURL(data as Blob);
      const link = Object.assign(document.createElement("a"), { href: url, download: "yeti-export.json" });
      link.click();
      URL.revokeObjectURL(url);
      setSaid("Done. Your file is downloaded. You can close this page.");
    } catch {
      // a refused refresh throws before anything is sent
      if (!session.signedIn()) return out();
      setSaid("I can't reach YETI right now.");
    }
  }

  if (ready === null) return null;
  return (
    <main className="signin">
      <h1>Take your things</h1>
      <p className="muted">Your own notes and memories, as one file. It&apos;s yours for 7 days after you&apos;re removed.</p>
      {ready ? (
        <button type="button" className="primary" onClick={() => void download()}>Download my data</button>
      ) : (
        <button type="button" className="primary" onClick={() => void startSignIn({ to: "/export" }).catch(() => setSaid(NO_ISSUER))}>Sign in</button>
      )}
      {said && <p role="status">{said}</p>}
    </main>
  );
}

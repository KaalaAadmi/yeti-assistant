"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { finishSignIn, localPath } from "@/auth";

/** Where the issuer sends the browser back. */
export default function Auth() {
  const router = useRouter();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const url = window.location.href;
    finishSignIn(url).then(
      (after) => {
        // the invite token travelled in this tab's storage, never in an address
        if (after.invite) window.sessionStorage.setItem("yeti.invite", after.invite);
        if (after.page) window.sessionStorage.setItem("yeti.after", JSON.stringify({ page: after.page, note: after.note }));
        router.replace(localPath(after.to));
      },
      () => {
        window.history.replaceState(null, "", "/auth");
        setFailed(true);
      },
    );
  }, [router]);

  return (
    <main className="signin">
      {failed ? (
        <>
          <p role="alert">Sign-in didn&apos;t finish. Please try again.</p>
          <a href="/">Back to YETI</a>
        </>
      ) : (
        <p className="muted">Signing you in…</p>
      )}
    </main>
  );
}

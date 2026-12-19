import { Redirect } from "expo-router";

import { useSession } from "../src/session";

/** Signed in goes to Chat. Signed out goes to the picker, or to the signed-out screen when access was removed. */
export default function Index() {
  const { me, removed } = useSession();
  if (me === undefined) return null;
  if (me) return <Redirect href="/chat" />;
  return <Redirect href={removed ? "/signed-out" : "/sign-in"} />;
}

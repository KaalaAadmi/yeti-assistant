import { Redirect } from "expo-router";

/** The sign-in sheet takes `yeti://auth` itself. Where the system opens the app with it instead,
 *  there is nothing to do here. */
export default function Auth() {
  return <Redirect href="/" />;
}

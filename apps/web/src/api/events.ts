import { type Deps, watchEvents as watch } from "@yeti/api-client";

import { CORE_URL } from "./client";
import { authFetch } from "./session";

export * from "@yeti/api-client";

/** The shared socket watcher, pointed at this app's core. */
export const watchEvents = (devUser: string, onEvent: Parameters<typeof watch>[1], deps: Partial<Deps> = {}) =>
  watch(devUser, onEvent, { baseUrl: CORE_URL, fetchImpl: authFetch, ...deps });

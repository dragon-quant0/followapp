import { useEffect, useRef } from "react";

import { setPushAlias, startPush } from "../platform/push";
import { api } from "./client";

// Notifications while the app is closed (JPush): registered once logged in,
// the alias removed on logout; a tapped notification hands its ticket on.
export function usePush(loggedIn: boolean, onOpened: (signalId: number | null) => void) {
  const opened = useRef(onOpened);
  opened.current = onOpened;

  useEffect(() => {
    if (!loggedIn) {
      setPushAlias(null);
      return;
    }
    startPush((signalId) => opened.current(signalId))
      .then(async (registrationId) => {
        if (registrationId) {
          const { push_alias } = await api.registerPush(registrationId);
          setPushAlias(push_alias);
        }
      })
      .catch(() => undefined);
  }, [loggedIn]);
}

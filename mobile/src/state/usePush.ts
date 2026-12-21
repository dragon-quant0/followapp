import { useCallback, useEffect, useRef, useState } from "react";

import {
  enableNotifications, notificationState, setPushAlias, startPush, type NotificationState, type PushTarget,
} from "../platform/push";
import { api } from "./client";

async function register(target: PushTarget | null) {
  if (target?.kind === "jpush") {
    const { push_alias } = await api.registerPush(target.registrationId);
    setPushAlias(push_alias);
  } else if (target?.kind === "web") {
    await api.registerWebPush(target);
  }
}

// Notifications while the app is closed: JPush in the app, Web Push in the web
// app; registered once logged in, the alias removed on logout; a tapped
// notification hands its ticket on. The web app turns them on with a tap.
export function usePush(loggedIn: boolean, vapidPublicKey: string, onOpened: (signalId: number | null) => void) {
  const opened = useRef(onOpened);
  opened.current = onOpened;
  const [state, setState] = useState<NotificationState>("pending");

  useEffect(() => {
    if (!loggedIn) {
      setPushAlias(null);
      return;
    }
    notificationState().then(setState).catch(() => undefined);
    startPush((signalId) => opened.current(signalId))
      .then(register)
      .catch(() => undefined)
      .finally(() => notificationState().then(setState).catch(() => undefined));
  }, [loggedIn]);

  const enable = useCallback(async () => {
    try {
      await register(await enableNotifications(vapidPublicKey));
    } finally {
      setState(await notificationState());
    }
  }, [vapidPublicKey]);

  return { state, enable };
}

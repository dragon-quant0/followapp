import { useCallback, useEffect, useState } from "react";

import type { Pick } from "../core/types";
import { api } from "./client";

// The member's picks, kept on the server; toggling updates the screen at once
// and goes back if the server refuses.
export function usePicks(active: boolean, onAuthError: (failure: unknown) => Promise<void>, onChanged: () => void) {
  const [picks, setPicks] = useState<Pick[]>([]);

  const load = useCallback(async () => {
    try {
      setPicks(await api.picks());
    } catch (failure) {
      await onAuthError(failure).catch(() => undefined);
    }
  }, [onAuthError]);

  useEffect(() => {
    if (active) {
      void load();
    } else {
      setPicks([]);
    }
  }, [active, load]);

  const toggle = useCallback(async (signalId: number) => {
    const picked = picks.some((pick) => pick.signal_id === signalId);
    const before = picks;
    setPicks(picked ? picks.filter((pick) => pick.signal_id !== signalId)
      : [{ signal_id: signalId, created_at: new Date().toISOString() }, ...picks]);
    try {
      if (picked) {
        await api.removePick(signalId);
      } else {
        await api.addPick(signalId);
        // the quotes now cover the new pick
        onChanged();
      }
    } catch (failure) {
      setPicks(before);
      await onAuthError(failure).catch(() => undefined);
    }
  }, [picks, onAuthError, onChanged]);

  const isPicked = useCallback((signalId: number) => picks.some((pick) => pick.signal_id === signalId), [picks]);

  return { picks, toggle, isPicked, reload: load };
}

export type Picks = ReturnType<typeof usePicks>;

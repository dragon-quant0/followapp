import { useCallback, useState } from "react";

import type { Chart } from "../core/types";
import { api } from "./client";

// A stock's chart, loaded when its screen opens and kept for the session.
export function useChart(onAuthError: (failure: unknown) => Promise<void>) {
  const [charts, setCharts] = useState<Record<string, Chart | "failed">>({});

  const open = useCallback(async (code: string) => {
    try {
      const chart = await api.kline(code);
      setCharts((known) => ({ ...known, [code]: chart }));
    } catch (failure) {
      setCharts((known) => ({ ...known, [code]: "failed" }));
      await onAuthError(failure).catch(() => undefined);
    }
  }, [onAuthError]);

  return { charts, open };
}

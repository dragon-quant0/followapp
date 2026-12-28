import { useCallback, useEffect, useState } from "react";

import type { Statement, StatementSummary } from "../core/types";
import { api } from "./client";

// The stored monthly statements and this month so far; a month's detail is
// loaded when opened and kept.
export function useStatements(active: boolean, onAuthError: (failure: unknown) => Promise<void>) {
  const [months, setMonths] = useState<StatementSummary[]>([]);
  const [current, setCurrent] = useState<Statement | null>(null);
  const [details, setDetails] = useState<Record<string, Statement>>({});
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [list, now] = await Promise.all([api.statements(), api.currentStatement()]);
      setMonths(list);
      setCurrent(now);
    } catch (failure) {
      await onAuthError(failure).catch(() => undefined);
    } finally {
      setLoading(false);
    }
  }, [onAuthError]);

  useEffect(() => {
    if (!active) {
      setMonths([]);
      setCurrent(null);
      setDetails({});
    }
  }, [active]);

  const open = useCallback(async (month: string) => {
    if (details[month]) {
      return;
    }
    try {
      const body = await api.statement(month);
      setDetails((known) => ({ ...known, [month]: body }));
    } catch (failure) {
      await onAuthError(failure).catch(() => undefined);
    }
  }, [details, onAuthError]);

  // "current": this month so far
  const detail = useCallback((month: string): Statement | null =>
    (month === "current" ? current : details[month] ?? null), [current, details]);

  return { months, current, loading, load, open, detail };
}

export type Statements = ReturnType<typeof useStatements>;

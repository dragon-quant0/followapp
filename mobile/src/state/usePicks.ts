import { useCallback, useEffect, useState } from "react";

import { PICK_DEFAULT_POSITION, PICK_MAX_ACTIVE, PICK_MAX_POSITION, PICK_MIN_POSITION } from "../core/constants";
import { zh } from "../core/i18n";
import { canPickMore, parsePosition } from "../core/picks";
import type { Pick } from "../core/types";
import { api } from "./client";

// the position dialog: which ticket, a new pick or a pick whose position changes
export interface PickQuestion {
  signalId: number;
  editing: boolean;
  initial: string;
  error: string;
}

// The member's picks, kept on the server: picking asks for the position first (empty:
// PICK_DEFAULT_POSITION), at most PICK_MAX_ACTIVE active at a time; the screen changes at
// once and goes back if the server refuses.
export function usePicks(active: boolean, onAuthError: (failure: unknown) => Promise<void>, onChanged: () => void,
  tell: (title: string, text: string) => void) {
  const [picks, setPicks] = useState<Pick[]>([]);
  const [question, setQuestion] = useState<PickQuestion | null>(null);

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

  const isPicked = useCallback((signalId: number) => picks.some((pick) => pick.signal_id === signalId), [picks]);

  const remove = useCallback(async (signalId: number) => {
    const before = picks;
    setPicks(picks.filter((pick) => pick.signal_id !== signalId));
    try {
      await api.removePick(signalId);
    } catch (failure) {
      setPicks(before);
      await onAuthError(failure).catch(() => undefined);
    }
  }, [picks, onAuthError]);

  // ☆ on a ticket: the dialog for a new pick, unless the limit is reached; ★ removes it
  const toggle = useCallback((signalId: number) => {
    if (isPicked(signalId)) {
      void remove(signalId);
    } else if (!canPickMore(picks)) {
      tell(zh.pickDialogTitle, zh.picksFull(PICK_MAX_ACTIVE));
    } else {
      setQuestion({ signalId, editing: false, initial: "", error: "" });
    }
  }, [isPicked, remove, picks, tell]);

  const editPosition = useCallback((signalId: number) => {
    const pick = picks.find((item) => item.signal_id === signalId);
    setQuestion({ signalId, editing: true, initial: pick ? String(pick.position_pct) : "", error: "" });
  }, [picks]);

  const answer = useCallback(async (text: string) => {
    if (!question) {
      return;
    }
    const position = parsePosition(text, PICK_DEFAULT_POSITION);
    if (position === null) {
      setQuestion({ ...question, initial: text, error: zh.pickPositionInvalid(PICK_MIN_POSITION, PICK_MAX_POSITION) });
      return;
    }
    const { signalId } = question;
    setQuestion(null);
    const before = picks;
    const rest = picks.filter((pick) => pick.signal_id !== signalId);
    const current = picks.find((pick) => pick.signal_id === signalId);
    setPicks([current ? { ...current, position_pct: position }
      : { signal_id: signalId, created_at: new Date().toISOString(), position_pct: position, state: "active" }, ...rest]);
    try {
      const saved = await api.addPick(signalId, position);
      setPicks((now) => now.map((pick) => (pick.signal_id === signalId ? saved : pick)));
      // the quotes now cover the new pick
      onChanged();
    } catch (failure) {
      setPicks(before);
      await onAuthError(failure).catch(() => undefined);
    }
  }, [question, picks, onAuthError, onChanged]);

  const dismiss = useCallback(() => setQuestion(null), []);

  return { picks, toggle, isPicked, editPosition, question, answer, dismiss, reload: load };
}

export type Picks = ReturnType<typeof usePicks>;

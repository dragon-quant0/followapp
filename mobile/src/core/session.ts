// Where a moment falls in the trading day (China time), for the Android app's
// receiving in the background: it runs from the app's opening until the close.
import {
  CHINA_OFFSET_MS, LUNCH_END_MINUTE, LUNCH_START_MINUTE, SESSION_END_MINUTE, SESSION_START_MINUTE,
} from "./constants";

// closed: Saturday or Sunday; before / session / lunch: the service runs once the app was
// opened; after: the close has passed, it stops. Holidays on weekdays count as trading days.
export type SessionPhase = "closed" | "before" | "session" | "lunch" | "after";

const MINUTE_MS = 60 * 1000;
const DAY_MINUTES = 24 * 60;
const SATURDAY = 6;
const SUNDAY = 0;
const RECEIVING: ReadonlySet<SessionPhase> = new Set(["before", "session", "lunch"]);

function chinaDay(now: number): { weekday: number; minute: number; midnight: number } {
  const china = new Date(now + CHINA_OFFSET_MS);
  const midnight = Date.UTC(china.getUTCFullYear(), china.getUTCMonth(), china.getUTCDate()) - CHINA_OFFSET_MS;
  return { weekday: china.getUTCDay(), minute: china.getUTCHours() * 60 + china.getUTCMinutes(), midnight };
}

export function sessionPhase(now: number): SessionPhase {
  const { weekday, minute } = chinaDay(now);
  if (weekday === SATURDAY || weekday === SUNDAY) {
    return "closed";
  }
  if (minute < SESSION_START_MINUTE) {
    return "before";
  }
  if (minute < LUNCH_START_MINUTE) {
    return "session";
  }
  if (minute < LUNCH_END_MINUTE) {
    return "lunch";
  }
  return minute < SESSION_END_MINUTE ? "session" : "after";
}

export function keepsReceiving(phase: SessionPhase): boolean {
  return RECEIVING.has(phase);
}

// the next moment the phase changes (ms): a boundary of the day, or the next midnight
export function nextPhaseChange(now: number): number {
  const { minute, midnight } = chinaDay(now);
  const next = [SESSION_START_MINUTE, LUNCH_START_MINUTE, LUNCH_END_MINUTE, SESSION_END_MINUTE, DAY_MINUTES]
    .find((boundary) => boundary > minute) ?? DAY_MINUTES;
  return midnight + next * MINUTE_MS;
}

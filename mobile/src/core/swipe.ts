// A sideways swipe between the home screen's tabs.
import { SWIPE_MIN_DISTANCE, SWIPE_RATIO, SWIPE_START_DISTANCE } from "./constants";

// 1: to the next tab (the finger moved left), -1: to the previous one, 0: not a swipe
export function swipeStep(dx: number, dy: number): -1 | 0 | 1 {
  if (Math.abs(dx) < SWIPE_MIN_DISTANCE || Math.abs(dx) < SWIPE_RATIO * Math.abs(dy)) {
    return 0;
  }
  return dx < 0 ? 1 : -1;
}

// a move that may become a swipe: sideways more than up or down
export function isSideways(dx: number, dy: number): boolean {
  return Math.abs(dx) > SWIPE_START_DISTANCE && Math.abs(dx) > SWIPE_RATIO * Math.abs(dy);
}

// the tab `step` away from `current`; the first and the last stay where they are
export function adjacent<T>(items: readonly T[], current: T, step: -1 | 0 | 1): T {
  const index = items.indexOf(current) + step;
  return items[Math.max(0, Math.min(items.length - 1, index))];
}

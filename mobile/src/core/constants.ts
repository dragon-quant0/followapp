// The numbers the app's rules use, in one place. Those the server enforces too
// mirror followapp/picks.py; a chart's own sizes are in chart.ts.

// a pick's share of the account when the member leaves it empty, % (followapp/picks.py)
export const PICK_DEFAULT_POSITION = 30;
// active picks at one time: watch items in the pool and open trades (followapp/picks.py)
export const PICK_MAX_ACTIVE = 4;
// what a pick's position may be, % of the account (the server: above 0, at most 100)
export const PICK_MIN_POSITION = 0.1;
export const PICK_MAX_POSITION = 100;

// a sideways swipe on the home screen moves one tab when it is at least this long
// (points) and SWIPE_RATIO times longer than it is high
export const SWIPE_MIN_DISTANCE = 60;
export const SWIPE_RATIO = 2;
// the home screen takes the touch from the list once a sideways move is this long
export const SWIPE_START_DISTANCE = 20;

// the watch pool drops an item this long after it expired (the next redraw)
export const EXPIRY_REDRAW_MS = 1000;
// a timer longer than this is not set (setTimeout's limit is about 24.8 days)
export const MAX_TIMER_MS = 2 ** 31 - 1;

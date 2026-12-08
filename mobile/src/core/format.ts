import { zh } from "./i18n";
import type { Signal, User } from "./types";

const CHINA_OFFSET_MS = 8 * 3600 * 1000;
const HOUR_MS = 3600 * 1000;

function pad(value: number): string {
  return String(value).padStart(2, "0");
}

// China has no daylight saving, so a fixed +8h avoids relying on Intl time
// zone support in the JS engine.
export function formatTime(iso: string): string {
  const date = new Date(new Date(iso).getTime() + CHINA_OFFSET_MS);
  return `${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())} ${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}`;
}

// the time of day in China, HH:MM:SS
export function clockTime(now: number): string {
  const date = new Date(now + CHINA_OFFSET_MS);
  return `${pad(date.getUTCHours())}:${pad(date.getUTCMinutes())}:${pad(date.getUTCSeconds())}`;
}

// the first moment of `now`'s calendar month in China, in ms
export function chinaMonthStart(now: number): number {
  const china = new Date(now + CHINA_OFFSET_MS);
  return Date.UTC(china.getUTCFullYear(), china.getUTCMonth(), 1) - CHINA_OFFSET_MS;
}

export function displayCode(code: string): string {
  return code.replace(/\.(XSHG|XSHE|SH|SZ|BJ)$/i, "");
}

// East Money's mobile quote page (K-line and minute chart) of a stock: market
// 1 is Shanghai, 0 Shenzhen and Beijing.
export function quotePageUrl(code: string): string {
  const [number, exchange = ""] = code.split(".");
  const shanghai = exchange ? /^(XSHG|SH)$/i.test(exchange) : number.startsWith("6");
  return `https://wap.eastmoney.com/quote/stock/${shanghai ? 1 : 0}.${number}.html`;
}

export function actionLabel(signal: Signal): string {
  return zh.actions[signal.action] ?? signal.action;
}

export function formatChange(changePct: number): string {
  return `${changePct >= 0 ? "+" : ""}${changePct.toFixed(2)}%`;
}

export function changeSince(price: number | undefined, reference: number | null | undefined): number | null {
  if (!price || !reference || reference <= 0) {
    return null;
  }
  return (price / reference - 1) * 100;
}

const TRADING_POLL_MS = 15_000;
const IDLE_POLL_MS = 300_000;

// Holidays are not known here: on those weekdays the fast rate just returns
// the same cached quote.
export function quotePollInterval(now: number): number {
  const china = new Date(now + CHINA_OFFSET_MS);
  const day = china.getUTCDay();
  const minutes = china.getUTCHours() * 60 + china.getUTCMinutes();
  const session = day >= 1 && day <= 5 && minutes >= 9 * 60 + 15 && minutes <= 15 * 60 + 5;
  return session ? TRADING_POLL_MS : IDLE_POLL_MS;
}

export function remainingText(expiresAt: string, now: number): string {
  const left = new Date(expiresAt).getTime() - now;
  if (left <= 0) {
    return zh.expired;
  }
  const days = Math.floor(left / (24 * HOUR_MS));
  if (days >= 1) {
    return `${zh.remaining} ${days} ${zh.days}`;
  }
  return `${zh.remaining} ${Math.max(1, Math.ceil(left / HOUR_MS))} ${zh.hours}`;
}

export function describeSignal(signal: Signal): string {
  const stock = `${signal.name} ${displayCode(signal.code)}`.trim();
  if (signal.action === "watch") {
    return `${actionLabel(signal)} ${stock}`;
  }
  if (signal.action === "reduce" || signal.action === "clear") {
    const change = signal.change_pct === null ? "" : ` ${zh.change} ${formatChange(signal.change_pct)}`;
    return `${actionLabel(signal)} ${stock}${change}`;
  }
  return `${actionLabel(signal)} ${stock} ${zh.targetPosition} ${signal.position_pct}%`;
}

export function accessText(user: User): string {
  if (user.status === "disabled") {
    return zh.accessDisabled;
  }
  if (user.status === "paused") {
    return zh.accessPaused;
  }
  if (user.lifetime) {
    return zh.accessLifetime;
  }
  return user.entitled ? `${zh.accessActive} ${user.paid_until}` : `${zh.accessExpired}（${user.paid_until}）`;
}

import { ServerPool } from "./failover";
import type {
  AppConfig, Chart, CodePurpose, CodeSent, LoginResponse, Order, Payment, Pick, PlanList, Position, Quote, Signal,
  Statement, StatementSummary, User,
} from "./types";

// The transport is injected (fetch in the app, a fake in the tests), so this
// file needs neither DOM types nor AbortController.
export interface HttpRequest {
  method: string;
  headers: Record<string, string>;
  body?: string;
  timeoutMs: number;
}

export interface HttpResponse {
  status: number;
  ok: boolean;
  json(): Promise<unknown>;
}

export type FetchLike = (url: string, init: HttpRequest) => Promise<HttpResponse>;

// setPrototypeOf keeps instanceof working when a build down-levels classes to ES5.
export class ApiError extends Error {
  constructor(readonly status: number, readonly detail: unknown) {
    super(`HTTP ${status}`);
    Object.setPrototypeOf(this, ApiError.prototype);
  }
}

export class NetworkError extends Error {
  constructor(message: string) {
    super(message);
    Object.setPrototypeOf(this, NetworkError.prototype);
  }
}

export interface DeviceInfo {
  id: string;
  name: string;
  platform: "android" | "ios" | "harmony" | "web" | "other";
}

export function errorDetail(error: unknown): Record<string, unknown> {
  return error instanceof ApiError && typeof error.detail === "object" && error.detail !== null
    ? (error.detail as Record<string, unknown>) : {};
}

export function errorCode(error: unknown): string | undefined {
  if (error instanceof ApiError && typeof error.detail === "object" && error.detail !== null) {
    return (error.detail as { code?: string }).code;
  }
  return undefined;
}

export function isDeviceLimit(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409 && errorCode(error) === "device_limit";
}

export function isNotEntitled(error: unknown): boolean {
  return error instanceof ApiError && error.status === 403 && errorCode(error) === "not_entitled";
}

// The account field takes a phone number or an email address.
export function accountKind(account: string): "email" | "phone" {
  return account.includes("@") ? "email" : "phone";
}

export class ApiClient {
  token: string | null = null;

  constructor(
    readonly pool: ServerPool,
    private readonly fetchImpl: FetchLike,
    private readonly timeoutMs = 10_000,
  ) {}

  // Network errors and 5xx move on to the next server; 4xx are real answers.
  async request<T>(method: string, path: string, body?: unknown): Promise<T> {
    let lastError: unknown = null;
    for (const base of this.pool.ordered()) {
      try {
        const headers: Record<string, string> = { "Content-Type": "application/json" };
        if (this.token) {
          headers.Authorization = `Bearer ${this.token}`;
        }
        const response = await this.fetchImpl(base + path, {
          method,
          headers,
          body: body === undefined ? undefined : JSON.stringify(body),
          timeoutMs: this.timeoutMs,
        });
        if (response.status >= 500) {
          this.pool.markBad(base);
          lastError = new ApiError(response.status, null);
          continue;
        }
        this.pool.markGood(base);
        const data = (await response.json().catch(() => null)) as { detail?: unknown } | null;
        if (!response.ok) {
          throw new ApiError(response.status, data?.detail ?? data);
        }
        return data as T;
      } catch (error) {
        if (error instanceof ApiError) {
          throw error;
        }
        this.pool.markBad(base);
        lastError = error;
      }
    }
    throw new NetworkError(`no server reachable: ${String(lastError)}`);
  }

  login(account: string, password: string, device: DeviceInfo): Promise<LoginResponse> {
    return this.request<LoginResponse>("POST", "/api/login", {
      account,
      password,
      device_id: device.id,
      device_name: device.name,
      platform: device.platform,
    });
  }

  // Login with a code sent to the account's phone or email (sendCode(account, "login")).
  loginWithCode(account: string, code: string, device: DeviceInfo): Promise<LoginResponse> {
    return this.request<LoginResponse>("POST", "/api/login/code", {
      account,
      code,
      device_id: device.id,
      device_name: device.name,
      platform: device.platform,
    });
  }

  // Fingerprint login: a key for this device that the app keeps behind the
  // phone's fingerprint or face check, and the login with it.
  createLoginKey(): Promise<{ login_key: string }> {
    return this.request("PUT", "/api/login-key");
  }

  removeLoginKey(): Promise<{ ok: boolean }> {
    return this.request("DELETE", "/api/login-key");
  }

  loginWithKey(account: string, loginKey: string, device: DeviceInfo): Promise<LoginResponse> {
    return this.request<LoginResponse>("POST", "/api/login/key", {
      account,
      login_key: loginKey,
      device_id: device.id,
      device_name: device.name,
      platform: device.platform,
    });
  }

  appConfig(): Promise<AppConfig> {
    return this.request<AppConfig>("GET", "/api/config");
  }

  sendCode(account: string, purpose: CodePurpose): Promise<CodeSent> {
    return this.request<CodeSent>("POST", "/api/codes", { account, purpose });
  }

  // A new account with a trial, bound to this device; band: without the trial approval (with
  // it, the band of the application counts).
  register(account: string, code: string, password: string, device: DeviceInfo, band?: string): Promise<LoginResponse> {
    return this.request<LoginResponse>("POST", "/api/register", {
      account,
      code,
      password,
      device_id: device.id,
      device_name: device.name,
      platform: device.platform,
      ...(band ? { band } : {}),
    });
  }

  // an application for the trial: the admin approves it, then the account registers with a code
  apply(account: string, name: string, note: string, band?: string): Promise<{ status: string }> {
    return this.request("POST", "/api/applications", { account, name, note, ...(band ? { band } : {}) });
  }

  // a request to move to another capital band (the admin decides); its own band withdraws it
  requestBand(band: string): Promise<User> {
    return this.request<User>("PUT", "/api/band-request", { band });
  }

  resetPassword(account: string, code: string, password: string): Promise<{ ok: boolean }> {
    return this.request("POST", "/api/password/reset", { account, code, password });
  }

  me(): Promise<User> {
    return this.request<User>("GET", "/api/me");
  }

  // withOpen: also every ticket of the open positions and of the member's picked trades
  signals(sinceId = 0, limit = 100, withOpen = false): Promise<Signal[]> {
    return this.request<Signal[]>("GET", `/api/signals?since_id=${sinceId}&limit=${limit}${withOpen ? "&with_open=true" : ""}`);
  }

  watch(): Promise<Signal[]> {
    return this.request<Signal[]>("GET", "/api/watch");
  }

  positions(): Promise<Position[]> {
    return this.request<Position[]>("GET", "/api/positions");
  }

  // Real-time quotes of everything in the watch pool or held.
  quotes(): Promise<Quote[]> {
    return this.request<Quote[]>("GET", "/api/quotes");
  }

  ack(signalId: number): Promise<{ ok: boolean }> {
    return this.request("POST", `/api/signals/${signalId}/ack`);
  }

  picks(): Promise<Pick[]> {
    return this.request<Pick[]>("GET", "/api/picks");
  }

  // also changes the position of a pick the member has; no position: the server's default
  addPick(signalId: number, positionPct?: number): Promise<Pick> {
    return this.request<Pick>("PUT", `/api/picks/${signalId}`,
      positionPct === undefined ? undefined : { position_pct: positionPct });
  }

  removePick(signalId: number): Promise<{ ok: boolean }> {
    return this.request("DELETE", `/api/picks/${signalId}`);
  }

  statements(): Promise<StatementSummary[]> {
    return this.request<StatementSummary[]>("GET", "/api/statements");
  }

  // This month so far at live prices.
  currentStatement(): Promise<Statement> {
    return this.request<Statement>("GET", "/api/statements/current");
  }

  statement(month: string): Promise<Statement> {
    return this.request<Statement>("GET", `/api/statements/${month}`);
  }

  // The web app's Web Push subscription for this device.
  registerWebPush(subscription: { endpoint: string; p256dh: string; auth: string; origin: string }): Promise<{ ok: boolean }> {
    return this.request("PUT", "/api/web-push", {
      endpoint: subscription.endpoint,
      keys: { p256dh: subscription.p256dh, auth: subscription.auth },
      origin: subscription.origin,
    });
  }

  removeWebPush(): Promise<{ ok: boolean }> {
    return this.request("DELETE", "/api/web-push");
  }

  // daily bars of a stock the tickets name, with the days of its tickets
  kline(code: string): Promise<Chart> {
    return this.request<Chart>("GET", `/api/kline?code=${encodeURIComponent(code)}`);
  }

  // what is on sale and how to pay; also for a member whose membership ran out
  plans(): Promise<PlanList> {
    return this.request<PlanList>("GET", "/api/plans");
  }

  orders(): Promise<Order[]> {
    return this.request<Order[]>("GET", "/api/orders");
  }

  // after paying the amount the plan shows: the trader confirms it, the membership is
  // extended and the payment recorded at that amount
  createOrder(tier: string, amount: number, note: string): Promise<Order> {
    return this.request<Order>("POST", "/api/orders", { tier, amount, note });
  }

  payments(): Promise<Payment[]> {
    return this.request<Payment[]>("GET", "/api/payments");
  }

  cancelOrder(id: number): Promise<Order> {
    return this.request<Order>("DELETE", `/api/orders/${id}`);
  }

  registerPush(registrationId: string): Promise<{ push_alias: string }> {
    return this.request("POST", "/api/devices", { registration_id: registrationId });
  }

  // no more pushes to this device once the member logged out on it
  logout(): Promise<{ ok: boolean }> {
    return this.request("POST", "/api/logout");
  }

  liveUrl(): string | null {
    if (!this.token) {
      return null;
    }
    return `${this.pool.current().replace(/^http/, "ws")}/ws?token=${encodeURIComponent(this.token)}`;
  }
}

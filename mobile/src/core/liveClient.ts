// Reconnecting WebSocket for live signals while the app is in the foreground (and off screen
// during the session on Android).

import type { LiveMessage } from "./types";

export interface SocketLike {
  onopen: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: (() => void) | null;
  onerror: (() => void) | null;
  send(data: string): void;
  close(): void;
}

export type SocketFactory = (url: string) => SocketLike;
export type LiveStatus = "connecting" | "online" | "offline" | "denied";

export interface LiveHandlers {
  onMessage(message: LiveMessage): void;
  onStatus?(status: LiveStatus): void;
  onConnectFailed?(url: string): void;
}

export interface Timers {
  setTimeout(callback: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
  setInterval(callback: () => void, ms: number): unknown;
  clearInterval(handle: unknown): void;
}

const defaultTimers: Timers = {
  setTimeout: (callback, ms) => setTimeout(callback, ms),
  clearTimeout: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  setInterval: (callback, ms) => setInterval(callback, ms),
  clearInterval: (handle) => clearInterval(handle as ReturnType<typeof setInterval>),
};

export function reconnectDelay(attempt: number): number {
  return Math.min(30_000, 1_000 * 2 ** Math.min(attempt, 5));
}

export class LiveClient {
  private socket: SocketLike | null = null;
  private attempts = 0;
  private running = false;
  private retryTimer: unknown = null;
  private heartbeat: unknown = null;

  constructor(
    private readonly urlFor: () => string | null,
    private readonly factory: SocketFactory,
    private readonly handlers: LiveHandlers,
    private readonly timers: Timers = defaultTimers,
    private readonly heartbeatMs = 25_000,
  ) {}

  start(): void {
    if (this.running) {
      return;
    }
    this.running = true;
    this.attempts = 0;
    this.connect();
  }

  stop(): void {
    this.running = false;
    this.clearTimers();
    const socket = this.socket;
    this.socket = null;
    socket?.close();
  }

  private clearTimers(): void {
    if (this.retryTimer !== null) {
      this.timers.clearTimeout(this.retryTimer);
      this.retryTimer = null;
    }
    if (this.heartbeat !== null) {
      this.timers.clearInterval(this.heartbeat);
      this.heartbeat = null;
    }
  }

  private connect(): void {
    if (!this.running) {
      return;
    }
    const url = this.urlFor();
    if (!url) {
      this.scheduleRetry();
      return;
    }
    this.handlers.onStatus?.("connecting");
    let opened = false;
    // pings since the server last said anything (it answers each with a pong): one left
    // unanswered by the next ping is a connection that died without a close (a lift, a tunnel)
    let unanswered = 0;
    const socket = this.factory(url);
    this.socket = socket;
    socket.onopen = () => {
      // a socket replaced or stopped meanwhile (the app went to the background) stays quiet
      if (this.socket !== socket) {
        return;
      }
      opened = true;
      this.attempts = 0;
      this.handlers.onStatus?.("online");
      this.heartbeat = this.timers.setInterval(() => {
        if (unanswered > 0) {
          socket.close();
          lost();
          return;
        }
        unanswered += 1;
        try {
          socket.send("ping");
        } catch {
          lost();
        }
      }, this.heartbeatMs);
    };
    socket.onmessage = (event) => {
      if (this.socket !== socket) {
        return;
      }
      unanswered = 0;
      let message: LiveMessage;
      try {
        message = JSON.parse(String(event.data)) as LiveMessage;
      } catch {
        return;
      }
      if (message.type === "denied") {
        this.handlers.onMessage(message);
        this.handlers.onStatus?.("denied");
        this.stop();
        return;
      }
      this.handlers.onMessage(message);
    };
    const lost = () => {
      if (this.socket !== socket) {
        return;
      }
      this.socket = null;
      this.clearTimers();
      if (!opened) {
        this.handlers.onConnectFailed?.(url);
      }
      this.handlers.onStatus?.("offline");
      this.scheduleRetry();
    };
    socket.onclose = lost;
    socket.onerror = lost;
  }

  private scheduleRetry(): void {
    if (!this.running) {
      return;
    }
    const delay = reconnectDelay(this.attempts);
    this.attempts += 1;
    this.retryTimer = this.timers.setTimeout(() => {
      this.retryTimer = null;
      this.connect();
    }, delay);
  }
}

// Mirrors followapp/schemas.py; keep both in sync when a field changes.

export type UserStatus = "active" | "paused" | "disabled";
// trial: what registration in the app starts; vvip never expires; reseller: any number of devices.
export type Tier = "trial" | "mid" | "high" | "vip" | "vvip" | "reseller";

// watch: enters the watch pool until expires_at; follow: open a position at
// position_pct of the account; add / reduce: move an open position to
// position_pct; clear: sell everything.
export type SignalAction = "watch" | "follow" | "add" | "reduce" | "clear";
export type Category = "watch" | "follow" | "exit";

export interface User {
  id: number;
  phone: string | null;
  email: string | null;
  name: string;
  tier: Tier;
  tier_label: string;
  status: UserStatus;
  paid_until: string | null;
  lifetime: boolean;
  entitled: boolean;
  device_limit: number;
  created_at: string;
  updated_at: string;
}

// Shown before login: which registration channels work, the trial, whom to contact.
export interface AppConfig {
  register_email: boolean;
  register_sms: boolean;
  login_email: boolean;
  login_sms: boolean;
  trial_days: number;
  contact: string;
}

export type CodePurpose = "register" | "reset" | "login";

export interface CodeSent {
  channel: "email" | "sms";
  expires_in: number;
  resend_after: number;
}

export interface Signal {
  id: number;
  created_at: string;
  action: SignalAction;
  code: string;
  name: string;
  position_pct: number;
  price_ref: number | null;
  note: string;
  strategy: string;
  retracted: boolean;
  retract_reason: string;
  expires_at: string | null;
  batch_id: string | null;
  converted_signal_id: number | null;
  entry_price: number | null;
  change_pct: number | null;
  held_days: number | null;
  entry_signal_id: number | null;
}

export interface Position {
  code: string;
  name: string;
  position_pct: number;
  entry_price: number;
  opened_at: string;
  signal_ids: number[];
}

export interface Quote {
  code: string;
  name: string;
  price: number;
  prev_close: number;
  change_pct: number;
  time: string;
}

export interface LoginResponse {
  token: string;
  user: User;
}

export type LiveMessage =
  | { type: "hello"; latest_id: number }
  | { type: "signal"; signal: Signal }
  | { type: "signals"; signals: Signal[] }
  | { type: "retract"; signal: Signal }
  | { type: "denied"; status: UserStatus; paid_until: string | null }
  | { type: "pong" };

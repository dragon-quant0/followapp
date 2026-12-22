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
  // the tickets on a pending order until then; null otherwise
  provisional_until?: string | null;
  device_limit: number;
  created_at: string;
  updated_at: string;
  // the capital band: its tickets, positions and statements are the member's
  band: string;
  band_label: string;
  // a band asked for, waiting for the admin; "" none
  band_request: string;
  // this device shows 开通 / 续费 (the console turns it on, for every device or this one)
  show_plans?: boolean;
}

// a capital band a new member chooses from (资金规模)
export interface BandOption {
  key: string;
  label: string;
}

// Shown before login: which registration channels work, the trial, whom to contact.
export interface AppConfig {
  register_email: boolean;
  register_sms: boolean;
  login_email: boolean;
  login_sms: boolean;
  trial_days: number;
  contact: string;
  // the server's VAPID key for the web app's notifications; "" when not set up
  vapid_public_key: string;
  // the trial is applied for (申请试用) and approved by the admin before the account registers
  trial_approval: boolean;
  // the capital bands to choose from
  bands: BandOption[];
}

export type CodePurpose = "register" | "reset" | "login";

// a tier on sale, as the trader set it in the admin console
export interface Plan {
  tier: string;
  label: string;
  price: number;
  // null: never expires
  months: number | null;
  // 0: any number of devices
  device_limit: number;
  note: string;
  // seats left in the tier for a new buyer; null: no limit
  seats_left: number | null;
  // the tier is full and this member does not pay for it already (its members always renew)
  sold_out: boolean;
}

export interface PlanList {
  plans: Plan[];
  payment_note: string;
  // a data: URL of the payment QR code; "" when there is none
  payment_qr: string;
  contact: string;
  // every plan is sold out for this member
  sold_out: boolean;
  // the trader confirms an order within this many hours; the tickets meanwhile
  grace_hours: number;
}

export interface Bar {
  date: string;
  open: number;
  close: number;
  high: number;
  low: number;
  volume: number;
}

// a ticket on the chart, on the day it was published
export interface ChartMark {
  date: string;
  action: SignalAction;
  price: number | null;
  signal_id: number;
}

export interface Chart {
  code: string;
  name: string;
  bars: Bar[];
  marks: ChartMark[];
}

export type OrderStatus = "pending" | "confirmed" | "rejected" | "cancelled";

export interface Order {
  id: number;
  tier: string;
  label: string;
  months: number | null;
  price: number;
  status: OrderStatus;
  member_note: string;
  admin_note: string;
  created_at: string;
  decided_at: string | null;
}

// a member's own payment: a confirmed order, or one the trader recorded
export interface Payment {
  id: number;
  kind: string;
  tier: string;
  amount: number;
  months: number | null;
  paid_on: string;
  order_id: number | null;
}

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
  // the strategy of the follow ticket that opened it ("": published by hand)
  strategy: string;
}

export interface Quote {
  code: string;
  name: string;
  price: number;
  prev_close: number;
  change_pct: number;
  time: string;
}

// A member's pick: a watch item or the follow ticket of a trade, with the share of the
// account the member puts in, to compare returns (followapp/picks.py).
export interface Pick {
  signal_id: number;
  created_at: string;
  position_pct: number;
  // active: in the pool / open, counts towards the limit; kept: a trade closed this month
  state: "active" | "kept";
}

// The virtual monthly statement (followapp/statements.py): following every
// ticket at its position and price; preview: this month so far.
export interface StatementSummary {
  month: string;
  return_pct: number;
  generated_at: string;
  fills: number;
  closed: number;
  holdings: number;
}

export interface Statement {
  month: string;
  preview: boolean;
  generated_at: string;
  return_pct: number;
  contributions: { code: string; name: string; contribution_pct: number }[];
  fills: { id: number; time: string; code: string; name: string; action: SignalAction; position_pct: number; price: number | null }[];
  closed: {
    code: string; name: string; opened_at: string | null; closed_at: string; entry_price: number | null;
    exit_price: number | null; change_pct: number | null; held_days: number | null;
  }[];
  holdings: {
    code: string; name: string; position_pct: number; entry_price: number; close_price: number | null;
    change_pct: number | null; opened_at: string;
  }[];
  stale: string[];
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

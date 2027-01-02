// Everything the page asks the service for.

export type Step =
  | { action: "list_orders" | "invalid" | "model_down" }
  | { action: "reply"; changed: boolean }
  | {
      action: "request_refund";
      order_id: string;
      cents: number;
      outcome: "pay" | "ask_a_person" | "refuse";
      rule: string;
      reason: string;
    };

export type Ask = Extract<Step, { action: "request_refund" }>;
export type Order = {
  id: string;
  item: string;
  paid_cents: number;
  refunded_cents: number;
  delivered: string | null;
  final_sale: boolean;
};
export type Approval = { id: string; customer: string; order_id: string; cents: number };
export type Entry = {
  at: string;
  order_id: string;
  cents: number;
  outcome: Ask["outcome"] | "rules_changed";
  rule: string;
  decided_by: string;
};
export type Said = { role: "user" | "assistant"; content: string };

export type Payment = {
  id: string;
  order_id: string;
  cents: number;
  state: "due" | "sent";
  notes: string[];
  provider_cents: number;
};
export type Rules = { return_days: number; person_above_cents: number };
type Totals = Record<Ask["outcome"], { count: number; cents: number }>;
export type Replay = {
  requests: number;
  before: Totals;
  after: Totals;
  changed: {
    cents: number;
    days: number | null;
    before: Ask["outcome"];
    after: Ask["outcome"];
    reason: string;
  }[];
};
export type Customer = "maya" | "omar" | "zara";

const SERVICE = import.meta.env.VITE_API_URL ?? "/api";
const KEPT = "refund-desk-visit";

// The token opens this visitor's own copy of the shop. It lives as long as the browser tab.
let visit: Promise<string> | null = null;

function openVisit(): Promise<string> {
  const kept = sessionStorage.getItem(KEPT);
  if (kept) return Promise.resolve(kept);
  return request<{ visit: string }>("/visits", { method: "POST" }).then((answer) => {
    sessionStorage.setItem(KEPT, answer.visit);
    return answer.visit;
  });
}

/** Forget this shop. The next request opens a new one. */
export function leave() {
  sessionStorage.removeItem(KEPT);
  visit = null;
}

export class VisitOver extends Error {}

async function request<T>(path: string, options: RequestInit): Promise<T> {
  const answer = await fetch(SERVICE + path, options);
  if (answer.ok) return answer.json();
  const { detail } = await answer.json().catch(() => ({ detail: null }));
  const words = typeof detail === "string" ? detail : `The service answered ${answer.status}.`;
  throw answer.status === 401 ? new VisitOver(words) : new Error(words);
}

async function call<T>(path: string, body?: object, key?: string): Promise<T> {
  visit ??= openVisit();
  const token = await visit.catch((error) => {
    visit = null; // so that the next click tries again
    throw error;
  });
  const headers: Record<string, string> = { "content-type": "application/json", "x-visit": token };
  if (key) headers["idempotency-key"] = key;
  const options = { method: body ? "POST" : "GET", headers, body: body && JSON.stringify(body) };
  return request<T>(path, options);
}

export const getOrders = (who: Customer) => call<Order[]>(`/customers/${who}/orders`);

/** Sends a message. If the line drops it tries once more with the same key, which can't pay twice. */
export async function sendMessage(who: Customer, text: string, history: Said[]) {
  const key = crypto.randomUUID();
  const send = () =>
    call<{ reply: string; steps: Step[]; model: string }>(
      `/customers/${who}/messages`,
      { text, history },
      key,
    );
  return send().catch((error) => {
    if (error instanceof TypeError) return send(); // fetch throws this when nothing answered
    throw error;
  });
}

export const getApprovals = () => call<Approval[]>("/approvals");

export const giveVerdict = (id: string, yes: boolean) =>
  call<{ outcome: string; reason: string }>(`/approvals/${encodeURIComponent(id)}`, { yes });

export const getTrail = (who: Customer | "everyone") => call<Entry[]>(`/customers/${who}/trail`);

export const getRules = () => call<Rules>("/rules");
export const tryRules = (rules: Rules) => call<Replay>("/rules/try", rules);
export const putRules = (rules: Rules) => call<Rules>("/rules", rules);

export const getPayments = () => call<Payment[]>("/payments");
export const breakPayment = () =>
  call<{ outcome: Ask["outcome"]; reason: string }>("/payments/break", {});

export const money = (cents: number) =>
  (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });

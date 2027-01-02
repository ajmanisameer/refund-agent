// Everything the page asks the service for, and who it asks as.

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
  outcome: Ask["outcome"];
  rule: string;
  decided_by: string;
};
export type Said = { role: "user" | "assistant"; content: string };

/** Who is using the page. On a laptop a name is enough. On AWS it takes a login token. */
export type Person = { name: string; staff: boolean; token?: string };

const { VITE_API_URL, VITE_LOGIN_REGION, VITE_LOGIN_CLIENT } = import.meta.env;
export const onAws = Boolean(VITE_LOGIN_CLIENT);

async function call<T>(who: Person, path: string, body?: object, key?: string): Promise<T> {
  const headers: Record<string, string> = { "content-type": "application/json" };
  if (who.token) headers.authorization = `Bearer ${who.token}`;
  else headers[who.staff ? "x-staff" : "x-customer"] = who.name;
  if (key) headers["idempotency-key"] = key;
  const answer = await fetch((VITE_API_URL ?? "/api") + path, {
    method: body ? "POST" : "GET",
    headers,
    body: body && JSON.stringify(body),
  });
  if (!answer.ok) {
    const { detail } = await answer.json().catch(() => ({ detail: null }));
    throw new Error(typeof detail === "string" ? detail : `The service answered ${answer.status}.`);
  }
  return answer.json();
}

export const getOrders = (who: Person) =>
  call<{ model: string; orders: Order[] }>(who, "/orders");

/** Sends a message. If the line drops it tries once more with the same key, which can't pay twice. */
export async function sendMessage(who: Person, text: string, history: Said[]) {
  const key = crypto.randomUUID();
  const send = () =>
    call<{ reply: string; steps: Step[] }>(who, "/messages", { text, history }, key);
  return send().catch((error) => {
    if (error instanceof TypeError) return send(); // fetch throws this when nothing answered
    throw error;
  });
}

export const getApprovals = (who: Person) => call<Approval[]>(who, "/approvals");

export const giveVerdict = (who: Person, id: string, yes: boolean) =>
  call<{ outcome: string; rule: string; reason: string }>(
    who,
    `/approvals/${encodeURIComponent(id)}`,
    { yes },
  );

export const getTrail = (who: Person, customer: string) =>
  call<Entry[]>(who, `/customers/${encodeURIComponent(customer)}/trail`);

/** Logs in with Cognito. The token is kept in memory only, so closing the page logs you out. */
export async function login(name: string, password: string): Promise<Person> {
  const answer = await fetch(`https://cognito-idp.${VITE_LOGIN_REGION}.amazonaws.com/`, {
    method: "POST",
    headers: {
      "content-type": "application/x-amz-json-1.1",
      "x-amz-target": "AWSCognitoIdentityProviderService.InitiateAuth",
    },
    body: JSON.stringify({
      AuthFlow: "USER_PASSWORD_AUTH",
      ClientId: VITE_LOGIN_CLIENT,
      AuthParameters: { USERNAME: name, PASSWORD: password },
    }),
  });
  const found = await answer.json();
  const token: string | undefined = found.AuthenticationResult?.AccessToken;
  if (!token) throw new Error("That name and password don't match.");
  // Only decides which page to show. The service checks the token itself.
  const claims = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
  return {
    name: claims.username,
    staff: (claims["cognito:groups"] ?? []).includes("staff"),
    token,
  };
}

export const money = (cents: number) =>
  (cents / 100).toLocaleString("en-US", { style: "currency", currency: "USD" });

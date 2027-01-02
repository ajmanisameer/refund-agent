import { type FormEvent, useEffect, useState } from "react";
import {
  type Approval,
  type Entry,
  getApprovals,
  getTrail,
  giveVerdict,
  money,
  type Person,
} from "./api";

const OUTCOMES = { pay: "Paid", ask_a_person: "Sent to a person", refuse: "Refused" };

export function Staff({ who }: { who: Person }) {
  const [waiting, setWaiting] = useState<Approval[] | null>(null);
  const [trail, setTrail] = useState<Entry[]>([]);
  const [customer, setCustomer] = useState("maya");
  const [typed, setTyped] = useState("maya");
  const [news, setNews] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh(name = customer) {
    try {
      const [approvals, lines] = await Promise.all([getApprovals(who), getTrail(who, name)]);
      setWaiting(approvals);
      setTrail(lines.toReversed());
    } catch (error) {
      setNews((error as Error).message);
    }
  }
  useEffect(() => {
    refresh(customer);
  }, [who, customer]);

  async function decide(approval: Approval, yes: boolean) {
    setBusy(true);
    try {
      const { outcome, reason } = await giveVerdict(who, approval.id, yes);
      const what = `${money(approval.cents)} on ${approval.order_id}`;
      setNews(outcome === "pay" ? `${what} approved.` : `${what} was not paid. ${reason}`);
    } catch (error) {
      setNews((error as Error).message);
    }
    await refresh();
    setBusy(false);
  }

  function search(event: FormEvent) {
    event.preventDefault();
    if (typed.trim()) setCustomer(typed.trim().toLowerCase());
  }

  return (
    <div className="staff">
      <section aria-labelledby="waiting">
        <h2 id="waiting">Waiting for you</h2>
        <p className="news" aria-live="polite">
          {news}
        </p>
        {waiting?.length === 0 && (
          <p className="hint">Nothing is waiting. Refunds above $100 come here first.</p>
        )}
        <ul className="approvals">
          {waiting?.map((a) => (
            <li key={a.id}>
              <b>{money(a.cents)}</b>
              <span>
                Order {a.order_id}, asked for by <span className="name">{a.customer}</span>
              </span>
              <button type="button" disabled={busy} onClick={() => decide(a, true)}>
                Approve
              </button>
              <button type="button" className="quiet" disabled={busy} onClick={() => decide(a, false)}>
                Refuse
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="log">
        <header>
          <h2 id="log">Decision log</h2>
          <form onSubmit={search}>
            <input
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              aria-label="Customer name"
            />
            <button className="quiet">Show</button>
          </form>
        </header>
        {trail.length === 0 ? (
          <p className="hint">No decisions for {customer} yet.</p>
        ) : (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Order</th>
                  <th className="number">Asked for</th>
                  <th>Decision</th>
                  <th>Rule</th>
                  <th>Decided by</th>
                </tr>
              </thead>
              <tbody>
                {trail.map((e) => (
                  <tr key={e.at}>
                    <td>
                      {new Date(e.at.split("#")[0]).toLocaleString([], {
                        dateStyle: "medium",
                        timeStyle: "short",
                      })}
                    </td>
                    <td>{e.order_id}</td>
                    <td className="number">{money(e.cents)}</td>
                    <td className={e.outcome}>{OUTCOMES[e.outcome]}</td>
                    <td>
                      <code>{e.rule}</code>
                    </td>
                    <td>{e.decided_by === "rules" ? "The rules" : e.decided_by}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="note">One line for every decision. On AWS, the service can add to this log but can't change it.</p>
      </section>
    </div>
  );
}

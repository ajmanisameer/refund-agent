import { useEffect, useState } from "react";
import {
  type Approval,
  type Entry,
  getApprovals,
  getTrail,
  giveVerdict,
  money,
  VisitOver,
} from "./api";
import type { Shared } from "./main";

const OUTCOMES = { pay: "Paid", ask_a_person: "Sent to a person", refuse: "Refused", rules_changed: "Rules changed" };
const LOGS = { maya: "Maya", omar: "Omar", zara: "Zara", everyone: "Rule changes" };

export function Staff({ shown, done, over }: Shared) {
  const [waiting, setWaiting] = useState<Approval[] | null>(null);
  const [trail, setTrail] = useState<Entry[]>([]);
  const [customer, setCustomer] = useState<keyof typeof LOGS>("maya");
  const [news, setNews] = useState("");
  const [busy, setBusy] = useState(false);

  async function refresh(name = customer) {
    try {
      const [approvals, lines] = await Promise.all([getApprovals(), getTrail(name)]);
      setWaiting(approvals);
      setTrail(lines.toReversed());
    } catch (error) {
      if (error instanceof VisitOver) return over();
      setNews((error as Error).message);
    }
  }
  useEffect(() => {
    if (shown) refresh(customer);
  }, [shown, customer]);

  async function decide(approval: Approval, yes: boolean) {
    setBusy(true);
    try {
      const { outcome, reason } = await giveVerdict(approval.id, yes);
      done("approve");
      const what = `${money(approval.cents)} on ${approval.order_id}`;
      setNews(outcome === "pay" ? `${what} approved.` : `${what} was not paid. ${reason}`);
    } catch (error) {
      setNews((error as Error).message);
    }
    await refresh();
    setBusy(false);
  }

  return (
    <div className="staff">
      <section aria-labelledby="waiting">
        <h2 id="waiting">Waiting for you</h2>
        <p className="news" aria-live="polite">
          {news}
        </p>
        {waiting?.length === 0 && (
          <p className="hint">Nothing is waiting. As Maya, ask for $320 back on the office chair, and it lands here.</p>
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
          <label>
            Show{" "}
            <select
              value={customer}
              onChange={(e) => setCustomer(e.target.value as keyof typeof LOGS)}
            >
              {Object.entries(LOGS).map(([name, label]) => (
                <option key={name} value={name}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </header>
        {trail.length === 0 ? (
          <p className="hint">Nothing in this log yet.</p>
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

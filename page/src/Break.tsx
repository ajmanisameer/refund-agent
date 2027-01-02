import { useEffect, useRef, useState } from "react";
import { breakPayment, getPayments, money, type Payment, VisitOver } from "./api";
import type { Shared } from "./main";

const WAIT_SECONDS = 45;
const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

export function Break({ done, over }: Shared) {
  const [payment, setPayment] = useState<Payment | null>(null);
  const [busy, setBusy] = useState(false);
  const [news, setNews] = useState("");
  const here = useRef(true);
  useEffect(() => {
    here.current = true;
    return () => {
      here.current = false;
    };
  }, []);

  async function start() {
    setBusy(true);
    setNews("");
    setPayment(null);
    try {
      const before = new Set((await getPayments()).map((p) => p.id));
      const decision = await breakPayment();
      if (decision.outcome !== "pay") {
        setNews(`There was no payment to break. ${decision.reason} "Start over" gives you a fresh shop.`);
        return;
      }
      for (let second = 0; second < WAIT_SECONDS && here.current; second++) {
        const mine = (await getPayments()).find((p) => !before.has(p.id));
        setPayment(mine ?? null);
        if (mine?.state === "sent") {
          done("break");
          return;
        }
        await pause(1000);
      }
      setNews("It's taking longer than usual. The payment is saved, so it will still go out.");
    } catch (error) {
      if (error instanceof VisitOver) over();
      else setNews((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const sent = payment?.state === "sent";
  return (
    <div className="staff">
      <section aria-labelledby="break">
        <h2 id="break">Break a payment halfway</h2>
        <p>
          This refunds $5 on Maya's bookshelf and stops the payment worker at the worst moment: the
          money is out, but nothing has been written down. Then it starts again.
        </p>
        <div className="actions">
          <button type="button" disabled={busy} onClick={start}>
            {busy ? "Watching it recover" : payment ? "Break another one" : "Break a payment"}
          </button>
          <span aria-live="polite">{news}</span>
        </div>
        {payment && (
          <>
            <ol className="steps" aria-live="polite">
              {payment.notes.map((note, n) => (
                <li key={n} className={note.includes("stopped") ? "refuse" : ""}>
                  {note}
                </li>
              ))}
              {!sent && <li className="hint">Waiting for the worker to start again</li>}
            </ol>
            <dl className="totals">
              <div className="on">
                <dt>The customer should get</dt>
                <dd>{money(payment.cents)}</dd>
              </div>
              <div className={payment.provider_cents ? "on" : ""}>
                <dt>The payment provider paid</dt>
                <dd>{money(payment.provider_cents)}</dd>
              </div>
            </dl>
          </>
        )}
        <p className="note">
          Every refund has its own id, and the provider pays an id only once. So trying again is always
          safe. The provider here is a pretend one.
        </p>
      </section>
    </div>
  );
}

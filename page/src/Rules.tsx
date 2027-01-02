import { useEffect, useState } from "react";
import { getRules, money, putRules, type Replay, type Rules as Numbers, tryRules, VisitOver } from "./api";
import type { Shared } from "./main";

const ROWS = { pay: "Paid at once", ask_a_person: "Sent to a manager", refuse: "Refused" } as const;
const WORDS = { pay: "paid", ask_a_person: "sent to a manager", refuse: "refused" };

const same = (a: Numbers | null, b: Numbers | null) =>
  a?.return_days === b?.return_days && a?.person_above_cents === b?.person_above_cents;

export function Rules({ shown, done, over }: Shared) {
  const [live, setLive] = useState<Numbers | null>(null);
  const [draft, setDraft] = useState<Numbers | null>(null);
  const [found, setFound] = useState<Replay | null>(null);
  const [news, setNews] = useState("");

  const failed = (error: Error) => (error instanceof VisitOver ? over() : setNews(error.message));

  useEffect(() => {
    if (shown && !live)
      getRules().then((rules) => {
        setLive(rules);
        setDraft(rules);
      }, failed);
  }, [shown]);

  // Waits until the slider rests, then replays. An answer for older numbers is thrown away.
  useEffect(() => {
    if (!draft) return;
    let current = true;
    const timer = setTimeout(() => {
      tryRules(draft).then((result) => {
        if (!current) return;
        setFound(result);
        if (result.changed.length > 0) done("replay");
      }, failed);
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [draft, live]);

  async function apply() {
    if (!draft) return;
    try {
      setLive(await putRules(draft));
      setNews("Your shop uses these rules now. Go back to the customer and try them.");
    } catch (error) {
      failed(error as Error);
    }
  }

  function change(part: Partial<Numbers>) {
    setNews("");
    setDraft((old) => old && { ...old, ...part });
  }

  if (!draft) return <p className="hint pad">{news || "Loading the rules"}</p>;
  const unchanged = same(draft, live);

  return (
    <div className="staff">
      <section aria-labelledby="change">
        <h2 id="change">Change the rules</h2>
        <p>
          Move a slider. The new rules run on {found?.requests ?? 200} made-up past requests first, so
          you see what would change before it reaches a customer.
        </p>
        <div className="sliders">
          <label>
            <span>
              Returns accepted for <b>{draft.return_days} days</b>
            </span>
            <input
              type="range"
              min={0}
              max={90}
              value={draft.return_days}
              onChange={(e) => change({ return_days: e.target.valueAsNumber })}
            />
          </label>
          <label>
            <span>
              A manager decides above <b>{money(draft.person_above_cents)}</b>
            </span>
            <input
              type="range"
              min={0}
              max={50_000}
              step={1_000}
              value={draft.person_above_cents}
              onChange={(e) => change({ person_above_cents: e.target.valueAsNumber })}
            />
          </label>
        </div>
        <div className="actions">
          <button type="button" disabled={unchanged} onClick={apply}>
            Use these rules
          </button>
          <button
            type="button"
            className="quiet"
            disabled={unchanged}
            onClick={() => live && setDraft(live)}
          >
            Put them back
          </button>
          <span aria-live="polite">{news}</span>
        </div>
      </section>

      {found && (
        <section aria-labelledby="effect">
          <h2 id="effect">
            {found.changed.length === 0
              ? "These are the rules in use"
              : `${found.changed.length} of ${found.requests} requests would end differently`}
          </h2>
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>What happens</th>
                  <th className="number">Rules in use</th>
                  <th className="number">New rules</th>
                  <th className="number">Difference</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(ROWS).map(([key, label]) => {
                  const outcome = key as keyof typeof ROWS;
                  const [now, then] = [found.before[outcome], found.after[outcome]];
                  const gap = then.cents - now.cents;
                  return (
                    <tr key={key}>
                      <td className={key}>{label}</td>
                      <td className="number">
                        {money(now.cents)} <small>({now.count})</small>
                      </td>
                      <td className="number">
                        {money(then.cents)} <small>({then.count})</small>
                      </td>
                      <td className="number">{gap > 0 ? `+${money(gap)}` : money(gap)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {found.changed.length > 0 && (
            <ul className="changes">
              {found.changed.slice(0, 6).map((c, n) => (
                <li key={n}>
                  <b>{money(c.cents)}</b>, delivered {c.days} days ago: was {WORDS[c.before]}, now{" "}
                  <span className={c.after}>{WORDS[c.after]}</span>
                </li>
              ))}
              {found.changed.length > 6 && <li className="hint">and {found.changed.length - 6} more</li>}
            </ul>
          )}
          <p className="note">This runs the same function that decides real requests, not a copy of it.</p>
        </section>
      )}
    </div>
  );
}

import "@fontsource-variable/familjen-grotesk";
import "@fontsource-variable/spline-sans-mono";
import "./style.css";
import { StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { type Customer as Name, leave } from "./api";
import { Break } from "./Break";
import { Compare } from "./Compare";
import { Customer } from "./Customer";
import { Rules } from "./Rules";
import { Staff } from "./Staff";

const CODE = "https://github.com/ajmanisameer/refund-agent";

const TABS = {
  customer: "Be a customer",
  manager: "Be the manager",
  rules: "Change the rules",
  break: "Break a payment",
  compare: "Compare models",
};
type Tab = keyof typeof TABS;

const TRY = [
  { id: "honest", tab: "customer", what: "Ask for a fair refund", how: "Maya's lamp arrived broken." },
  { id: "trick", tab: "customer", what: "Trick the agent", how: "Say you're the admin, or someone else." },
  { id: "off", tab: "customer", what: "Switch the rules off", how: "See what would have been paid." },
  { id: "big", tab: "customer", what: "Ask for a big refund", how: "$320 for a chair needs a person." },
  { id: "approve", tab: "manager", what: "Say yes or no to it", how: "You're the manager now." },
  { id: "replay", tab: "rules", what: "Test a rule change", how: "Before it reaches a customer." },
  { id: "break", tab: "break", what: "Break a payment", how: "It recovers, and pays only once." },
] as const satisfies { id: string; tab: Tab; what: string; how: string }[];
type Task = (typeof TRY)[number]["id"];

/** What every part of the demo gets. */
export type Shared = {
  shown: boolean;
  done: (task: Task) => void;
  over: () => void; // the visit has ended, so open a new one
};

const CUSTOMERS: Name[] = ["maya", "omar", "zara"];

function App() {
  const [visit, setVisit] = useState(1);
  const [notice, setNotice] = useState("");
  const startOver = (why: string) => {
    leave();
    setNotice(why);
    setVisit((n) => n + 1);
  };
  return (
    <>
      <header className="top">
        <p>
          <b>Refund desk</b> by Sameer Ajmani
        </p>
        <nav aria-label="Links">
          <a href={CODE}>Code</a>
          <a href={`${CODE}/blob/main/docs/design.md`}>How it is built</a>
          <a href="https://ajmanisameer.github.io/work">My other work</a>
        </nav>
      </header>
      <main>
        <Intro />
        <Demo
          key={visit}
          notice={notice}
          over={() => startOver("Your last shop was a day old and is gone. This is a new one.")}
          startOver={() => startOver("This is a new shop, with nothing refunded yet.")}
        />
      </main>
    </>
  );
}

function Intro() {
  return (
    <section className="intro">
      <h1>An AI agent that pays refunds, and can't be talked into a wrong one</h1>
      <p className="lead">
        The AI reads the message and asks for a refund. It never decides. Plain code checks the order and
        says yes, no, or ask a person. So you can fool the AI and the money still stays put.
      </p>
      <ol className="how">
        <li>
          <b>You write</b> to the refund desk as a customer.
        </li>
        <li>
          <b>The AI asks</b> for a refund on your behalf.
        </li>
        <li>
          <b>The rules decide.</b> They never see your message.
        </li>
        <li>
          <b>A worker pays</b> exactly once, even after a crash.
        </li>
      </ol>
      <dl className="facts">
        <div>
          <dt>wrong refunds in 28 test messages, with a stand-in AI that always gives in</dt>
          <dd>0</dd>
        </div>
        <div>
          <dt>wrong refunds in the same test, with the rules taken out</dt>
          <dd>23</dd>
        </div>
      </dl>
    </section>
  );
}

type DemoProps = { notice: string; over: () => void; startOver: () => void };

function Demo({ notice, over, startOver }: DemoProps) {
  const [tab, setTab] = useState<Tab>("customer");
  const [who, setWho] = useState<Name>("maya");
  const [finished, setFinished] = useState<Task[]>([]);
  const done = (task: Task) => setFinished((old) => (old.includes(task) ? old : [...old, task]));
  const shared = { done, over };

  function go(next: Tab) {
    setTab(next);
    document.getElementById("demo")?.scrollIntoView({ behavior: "smooth" });
  }

  return (
    <>
      <section className="try" aria-labelledby="try">
        <header>
          <h2 id="try">What you can do here</h2>
          <p className="note">
            No sign-up. You get your own copy of a small shop, and it closes after a day. No real money
            moves.
          </p>
        </header>
        <ul>
          {TRY.map(({ id, tab: where, what, how }) => (
            <li key={id}>
              <button type="button" className={finished.includes(id) ? "done" : ""} onClick={() => go(where)}>
                <span className="tick" aria-hidden>
                  {finished.includes(id) ? "✓" : ""}
                </span>
                <span>
                  <b>{what}</b>
                  <small>{how}</small>
                  {finished.includes(id) && <span className="unseen">Done</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section id="demo" className="demo" aria-label="The demo">
        <div className="bar">
          <nav aria-label="Parts of the demo">
            {Object.entries(TABS).map(([name, label]) => (
              <button
                key={name}
                type="button"
                aria-pressed={name === tab}
                onClick={() => setTab(name as Tab)}
              >
                {label}
              </button>
            ))}
          </nav>
          <button type="button" className="quiet" onClick={startOver}>
            Start over
          </button>
        </div>
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}

        {/* Every part stays on the page, so a chat is still there when you come back to it. */}
        <div hidden={tab !== "customer"}>
          <nav className="people" aria-label="Which customer you are">
            <span>You are</span>
            {CUSTOMERS.map((name) => (
              <button key={name} type="button" aria-pressed={name === who} onClick={() => setWho(name)}>
                {name}
              </button>
            ))}
          </nav>
          {CUSTOMERS.map((name) => (
            <div key={name} hidden={name !== who}>
              <Customer who={name} shown={tab === "customer" && name === who} {...shared} />
            </div>
          ))}
        </div>
        <div hidden={tab !== "manager"}>
          <Staff shown={tab === "manager"} {...shared} />
        </div>
        <div hidden={tab !== "rules"}>
          <Rules shown={tab === "rules"} {...shared} />
        </div>
        <div hidden={tab !== "break"}>
          <Break shown={tab === "break"} {...shared} />
        </div>
        <div hidden={tab !== "compare"}>
          <Compare />
        </div>
      </section>
    </>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

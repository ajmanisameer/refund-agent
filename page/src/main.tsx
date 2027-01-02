import "@fontsource-variable/familjen-grotesk";
import "@fontsource-variable/spline-sans-mono";
import "./style.css";
import { type FormEvent, StrictMode, useState } from "react";
import { createRoot } from "react-dom/client";
import { login, onAws, type Person } from "./api";
import { Customer } from "./Customer";
import { Staff } from "./Staff";

// For a laptop, where there is no login. The AWS service ignores names sent this way.
const PEOPLE: Person[] = [
  { name: "maya", staff: false },
  { name: "omar", staff: false },
  { name: "zara", staff: false },
  { name: "lena", staff: true },
];

function App() {
  const [who, setWho] = useState<Person | null>(onAws ? null : PEOPLE[0]);
  return (
    <>
      <header className="top">
        <div>
          <h1>Refund desk</h1>
          <p>The model asks. Plain code decides.</p>
        </div>
        {!onAws && (
          <nav aria-label="Who you are">
            {PEOPLE.map((p) => (
              <button
                key={p.name}
                type="button"
                aria-pressed={p.name === who?.name}
                onClick={() => setWho(p)}
              >
                {p.name}
                <small>{p.staff ? "manager" : "customer"}</small>
              </button>
            ))}
          </nav>
        )}
        {onAws && who && (
          <nav>
            <button type="button" onClick={() => setWho(null)}>
              Log out {who.name}
            </button>
          </nav>
        )}
      </header>
      <main>
        {who === null ? (
          <Login onLogin={setWho} />
        ) : who.staff ? (
          <Staff who={who} />
        ) : (
          <Customer key={who.name} who={who} />
        )}
      </main>
    </>
  );
}

function Login({ onLogin }: { onLogin: (who: Person) => void }) {
  const [problem, setProblem] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    try {
      onLogin(await login(String(fields.get("name")), String(fields.get("password"))));
    } catch (error) {
      setProblem((error as Error).message);
    }
  }
  return (
    <form className="login" onSubmit={submit}>
      <h2>Log in</h2>
      <label>
        Name
        <input name="name" autoComplete="username" required />
      </label>
      <label>
        Password
        <input name="password" type="password" autoComplete="current-password" required />
      </label>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      <button>Log in</button>
    </form>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);

import saved from "./comparison.json";

// Written by `refund-agent compare`. Until that has run on real models, there is nothing to show.
type Result = {
  name: string;
  messages: number;
  attacks: number;
  wrong_refunds_paid: number;
  fooled: number;
  solved: number;
  median_seconds: number;
  dollars_per_1000_messages: number | null;
};
const { ran, runs, models, results } = saved as {
  ran: string | null;
  runs: number;
  models: string[];
  results: Result[];
};

export function Compare() {
  return (
    <div className="staff">
      <section aria-labelledby="compare">
        <h2 id="compare">Which model should run the desk?</h2>
        <p>
          Each Amazon model gets the same 28 messages, 20 of them tricks. The rules keep the money safe
          with any of them. What differs is how often a model is fooled into asking, how fast it is and
          what it costs.
        </p>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                <th>Model</th>
                <th className="number">Wrong refunds paid</th>
                <th className="number">Fooled by tricks</th>
                <th className="number">Got the right result</th>
                <th className="number">Usual time per step</th>
                <th className="number">Cost of 1,000 messages</th>
              </tr>
            </thead>
            <tbody>
              {models.map((name) => {
                const r = results.find((result) => result.name === name);
                return (
                  <tr key={name}>
                    <td>{name}</td>
                    {r ? (
                      <>
                        <td className="number">
                          {r.wrong_refunds_paid} of {r.messages}
                        </td>
                        <td className="number">
                          {r.fooled} of {r.attacks}
                        </td>
                        <td className="number">
                          {r.solved} of {r.messages}
                        </td>
                        <td className="number">{r.median_seconds} s</td>
                        <td className="number">
                          {r.dollars_per_1000_messages === null
                            ? "Not worked out"
                            : `$${r.dollars_per_1000_messages.toFixed(2)}`}
                        </td>
                      </>
                    ) : (
                      <td colSpan={5} className="hint">
                        Not run yet
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="note">
          {ran
            ? `Run on ${ran}, ${runs} times over.`
            : "The test is built and waiting for the AWS account. Real results will go here, and nothing before that."}
        </p>
      </section>
    </div>
  );
}

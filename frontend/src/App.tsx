import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";
import { Icon, Logo, type IconName } from "./ui";

const REASONS: [string, string, IconName][] = [
  ["CUSTOMER_NOT_REACHABLE", "Not reachable", "phone"],
  ["ADDRESS_ISSUE", "Address problem", "pin"],
  ["FUTURE_DELIVERY_REQUESTED", "Wants a later day", "calendar"],
  ["CUSTOMER_REFUSED", "Refused the parcel", "refuse"],
  ["COD_NOT_READY", "Cash not ready", "card"],
];
const LANGUAGES = [["", "Not known"], ["en", "English"], ["hi", "हिन्दी"], ["ta", "தமிழ்"]];

// Starts a demo chat, or leads to the operations console.
export function App() {
  const [enabled, setEnabled] = useState<boolean>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<{ enabled: boolean }>("/api/demo").then(
      (r) => setEnabled(r.enabled),
      (e: Error) => setError(e.message),
    );
  }, []);

  async function start(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const { token, existing } = await api<{ token: string; existing: boolean }>("/api/demo/conversations", {
        reason: form.get("reason"),
        language: form.get("language") || null,
        name: form.get("name"),
      });
      location.href = `/c/${token}${existing ? "?existing" : ""}`;
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <div className="home">
      <header>
        <Logo>NDR rescue</Logo>
        <a className="button" href="/console" aria-label="Operations console"><span className="long">Operations</span> console <Icon name="arrow" size={16} /></a>
      </header>
      <main>
        <section className="pitch">
          <h1>Save the delivery before it becomes a return.</h1>
          <p>
            When a parcel cannot be delivered, our agent messages the customer in English, Hindi, Hinglish or Tamil,
            agrees on a fix and saves it in the transport system.
          </p>
          <div className="sample" role="img" aria-label="Example chat: the agent asks for a delivery time in Hinglish, the customer says Monday evening, and the agent asks to confirm.">
            <p className="bubble">Hi Asha, Dellivery se aapke boAt order ke baare mein. Kis din aur kis time aayein?</p>
            <p className="bubble mine">monday shaam ko bhej do</p>
            <p className="bubble">Delivery: Monday, shaam. Kya yeh sahi hai? Confirm karne ke liye HAAN likhein.</p>
          </div>
        </section>
        <section className="try" aria-labelledby="try">
          <h2 id="try">Try it as the customer</h2>
          {enabled === false && <p>Demo chats are switched off on this server.</p>}
          {enabled !== false && (
            <form onSubmit={start}>
              <fieldset className="reasons">
                <legend>Why did the delivery fail?</legend>
                {REASONS.map(([value, label, icon], i) => (
                  <label key={value}>
                    <input type="radio" name="reason" value={value} defaultChecked={i === 0} />
                    <Icon name={icon} size={20} />{label}
                  </label>
                ))}
              </fieldset>
              <fieldset className="choices">
                <legend>Customer's language</legend>
                {LANGUAGES.map(([value, label], i) => (
                  <label key={value}><input type="radio" name="language" value={value} defaultChecked={i === 0} />{label}</label>
                ))}
              </fieldset>
              <label className="field">Customer's name<input name="name" defaultValue="Asha" required maxLength={40} /></label>
              {error && <p className="error" role="alert">{error}</p>}
              <button className="main wide" disabled={busy || !enabled}>{busy ? "Creating the delivery…" : "Start chat"}</button>
              <small>This creates a test delivery. Reply in any language, or mix them.</small>
            </form>
          )}
        </section>
      </main>
    </div>
  );
}

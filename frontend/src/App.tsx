import { useEffect, useState, type FormEvent } from "react";
import { api } from "./api";

const REASONS = {
  CUSTOMER_NOT_REACHABLE: "Customer not reachable",
  ADDRESS_ISSUE: "Address problem",
  FUTURE_DELIVERY_REQUESTED: "Asked for a later delivery",
  CUSTOMER_REFUSED: "Customer refused the parcel",
  COD_NOT_READY: "Cash not ready",
};
const LANGUAGES = { "": "Not known", en: "English", hi: "Hindi", ta: "Tamil" };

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
      const { token } = await api<{ token: string }>("/api/demo/conversations", {
        reason: form.get("reason"),
        language: form.get("language") || null,
        name: form.get("name"),
      });
      location.href = `/c/${token}`;
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="start">
      <h1>Dellivery NDR rescue</h1>
      {enabled === false && <p>Demo chats are switched off on this server.</p>}
      {enabled && (
        <form onSubmit={start}>
          <p>Create a failed delivery and chat with the agent as the customer.</p>
          <label>
            Why the delivery failed
            <select name="reason">
              {Object.entries(REASONS).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            Customer's language
            <select name="language">
              {Object.entries(LANGUAGES).map(([value, label]) => (
                <option key={value} value={value}>{label}</option>
              ))}
            </select>
          </label>
          <label>
            Customer's name
            <input name="name" defaultValue="Asha" required maxLength={40} />
          </label>
          <button disabled={busy}>{busy ? "Creating…" : "Start chat"}</button>
        </form>
      )}
      <p className="to-console"><a href="/console">Open the operations console</a></p>
      {error && <p className="error" role="alert">{error}</p>}
    </main>
  );
}

import { useEffect, useState } from "react";

// Placeholder that proves the frontend reaches the API. Phase 6 replaces it.
export function App() {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    fetch("/health")
      .then((r) => r.json())
      .then((body: { status: string }) => setStatus(body.status))
      .catch(() => setStatus("unreachable"));
  }, []);

  return (
    <main>
      <h1>Dellivery NDR rescue</h1>
      <p>System status: {status}</p>
    </main>
  );
}

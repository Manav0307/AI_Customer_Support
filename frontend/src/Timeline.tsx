import { useEffect, useState } from "react";
import { api } from "./api";
import { Loading } from "./ui";

export type Entry = { at: string; actor: string; kind: string; title: string; detail: string };

const time = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", second: "2-digit" });
const day = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short" });

/** Every step for one shipment. `refresh` changes when there may be something new. */
export function Timeline({ url, refresh }: { url: string; refresh: unknown }) {
  const [entries, setEntries] = useState<Entry[]>();
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    api<Entry[]>(url).then(
      (e) => { if (current) { setEntries(e); setError(""); } },
      (e: Error) => current && setError(e.message),
    );
    return () => { current = false; };
  }, [url, refresh]);

  if (error) return <p className="error" role="alert">{error}</p>;
  if (!entries) return <Loading />;
  return <Steps entries={entries} />;
}

export function Steps({ entries }: { entries: Entry[] }) {
  return (
    <ol className="timeline">
      {entries.map((e, i) => (
        <li key={i} className={e.actor}>
          <time dateTime={e.at}>{day.format(new Date(e.at))}, {time.format(new Date(e.at))}</time>
          <strong>{e.title}</strong>
          {e.detail && <p>{e.detail}</p>}
        </li>
      ))}
    </ol>
  );
}

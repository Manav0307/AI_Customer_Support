import { useCallback, useEffect, useState } from "react";
import { api } from "./api";
import { LANGUAGES, ago } from "./labels";
import { Avatar, Icon, Loading } from "./ui";

type Settings = { brand: string; tone: string; languages: string[]; actions: string[] };
type Brand = Settings & { updated_by: string | null; updated_at: string | null };
type Data = { brands: Brand[]; examples: Record<string, string[]> };
const TONES: [string, string][] = [["neutral", "Neutral"], ["friendly", "Friendly"], ["formal", "Formal"]];
const SPOKEN = Object.entries(LANGUAGES).filter(([id]) => id !== "unknown");
const ACTIONS: [string, string][] = [
  ["reattempt", "Book a delivery slot"],
  ["address", "Correct the address"],
  ["payment-mode", "Switch to online payment"],
  ["rto", "Return the parcel"],
];
const names = (options: [string, string][], ids: string[]) =>
  ids.length === options.length ? "All" : options.filter(([id]) => ids.includes(id)).map(([, name]) => name).join(", ") || "None";

/** How the agent speaks and what it may do for each brand. */
export function Brands({ readOnly }: { readOnly: boolean }) {
  const [data, setData] = useState<Data>();
  const [editing, setEditing] = useState<string>();
  const [error, setError] = useState("");
  const load = useCallback(() => api<Data>("/api/brands").then(setData, (e: Error) => setError(e.message)), []);
  useEffect(() => { load(); }, [load]);
  if (!data) return error ? <p className="error" role="alert">{error}</p> : <Loading rows={5} />;
  const brand = data.brands.find((b) => b.brand === editing);
  return (
    <main className={brand ? "work split" : "work"}>
      <section className="list" aria-label="Brands">
        <p className="intro">
          These settings limit the agent, not your team. When the agent may not do something, it passes the chat to a person.
          STOP, privacy and the ban on promises apply to every brand and cannot be switched off.
        </p>
        <div className="scroll">
          <table className="cards brands">
            <thead><tr><th>Brand</th><th>Tone</th><th>Languages</th><th>The agent may</th><th>Changed</th></tr></thead>
            <tbody>
              {data.brands.map((b) => (
                <tr key={b.brand} className={b.brand === editing ? "selected" : undefined} onClick={() => setEditing(b.brand)}>
                  <td><div className="person"><Avatar name={b.brand} /><button className="link" onClick={(e) => { e.stopPropagation(); setEditing(b.brand); }}>{b.brand}</button></div></td>
                  <td data-label="Tone">{TONES.find(([id]) => id === b.tone)?.[1]}</td>
                  <td data-label="Languages">{names(SPOKEN, b.languages)}</td>
                  <td data-label="The agent may">{names(ACTIONS, b.actions)}</td>
                  <td data-label="Changed">{b.updated_at ? <>{ago(b.updated_at)}<small>{b.updated_by}</small></> : "Never"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      {brand && <Editor key={brand.brand} readOnly={readOnly} brand={brand} examples={data.examples} onClose={() => setEditing(undefined)} onSaved={load} />}
    </main>
  );
}

function Editor({ brand, readOnly, examples, onClose, onSaved }: {
  brand: Brand; readOnly: boolean; examples: Data["examples"]; onClose: () => void; onSaved: () => Promise<void>;
}) {
  const [settings, setSettings] = useState<Settings>({
    brand: brand.brand, tone: brand.tone, languages: brand.languages, actions: brand.actions,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  const change = (part: Partial<Settings>) => { setSettings({ ...settings, ...part }); setSaved(false); };
  const flip = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  async function save() {
    setBusy(true);
    setError("");
    try {
      await api("/api/brands", settings);
      await onSaved();
      setSaved(true);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy(false);
  }

  const boxes = (options: [string, string][], key: "languages" | "actions") =>
    options.map(([id, name]) => (
      <label key={id}><input type="checkbox" checked={settings[key].includes(id)} onChange={() => change({ [key]: flip(settings[key], id) })} /> {name}</label>
    ));
  return (
    <aside className="case" aria-label={`Settings for ${brand.brand}`}>
      <header><Avatar name={brand.brand} /><h2>{brand.brand}</h2><button className="icon-button" aria-label="Close" onClick={onClose}><Icon name="close" /></button></header>
      <form className="settings" onSubmit={(e) => { e.preventDefault(); save(); }}>
        <fieldset>
          <legend>Tone</legend>
          {TONES.map(([id, name]) => (
            <label key={id}><input type="radio" name="tone" checked={settings.tone === id} onChange={() => change({ tone: id })} /> {name}</label>
          ))}
          <div className="example" aria-live="polite">{examples[settings.tone].map((line) => <p key={line} className="bubble first">{line.replace("{brand}", brand.brand)}</p>)}</div>
        </fieldset>
        <fieldset>
          <legend>Languages the agent writes</legend>
          {boxes(SPOKEN, "languages")}
          <small>It still understands all four, and answers in the closest language you allow.</small>
        </fieldset>
        <fieldset>
          <legend>What the agent may do</legend>
          {boxes(ACTIONS, "actions")}
        </fieldset>
        {readOnly && <p className="note">Guests can try the options here, but not save them.</p>}
        {settings.languages.length === 0 && <p className="error" role="alert">Choose at least one language.</p>}
        {error && <p className="error" role="alert">{error}</p>}
        {saved && <p className="note" role="status">Saved. It applies from the agent's next message.</p>}
        <button className="main" disabled={busy || readOnly || settings.languages.length === 0}>{busy ? "Saving…" : "Save"}</button>
      </form>
    </aside>
  );
}

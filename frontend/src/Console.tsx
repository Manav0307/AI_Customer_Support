import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, api, query } from "./api";
import { Case } from "./Case";
import { GROUPS, LANGUAGES, OUTCOMES, REASONS, SOURCES, ago, handoff, reason } from "./labels";
import { Numbers, Summary } from "./Numbers";

type Row = {
  id: number; awb: string; brand: string; reason_code: string; customer_name: string;
  conversation_id: string | null; language: string | null; preferred_language: string | null;
  outcome: string | null; handoff_reason: string | null; owner: string | null; source: string | null;
  group: string; updated_at: string; last_sender: string | null;
};
type List = { rows: Row[]; counts: Record<string, number>; total: number; page: number; per_page: number };
const NO_FILTERS = { brand: "", language: "", reason: "", source: "", q: "" };

export function Console() {
  const [user, setUser] = useState<string | null>();
  const [error, setError] = useState("");
  useEffect(() => {
    api<{ name: string }>("/api/me").then(
      (r) => setUser(r.name),
      (e: ApiError) => (e.status === 401 ? setUser(null) : setError(e.message)),
    );
  }, []);
  if (error) return <main className="start"><p className="error" role="alert">{error}</p></main>;
  if (user === undefined) return <main className="start"><p role="status">Loading…</p></main>;
  return user ? <Desk user={user} onLogout={() => setUser(null)} /> : <Login onLogin={setUser} />;
}

function Login({ onLogin }: { onLogin: (name: string) => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      onLogin((await api<{ name: string }>("/api/login", { name: form.get("name"), password: form.get("password") })).name);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <main className="start">
      <h1>Operations console</h1>
      <form onSubmit={submit}>
        <label>Your name<input name="name" autoComplete="name" required minLength={2} maxLength={40} autoFocus /></label>
        <label>Team password<input name="password" type="password" autoComplete="current-password" required /></label>
        <button disabled={busy}>{busy ? "Logging in…" : "Log in"}</button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
    </main>
  );
}

/** Changes whenever the server says something is new, and after every reconnect. */
function useLive(onLoggedOut: () => void) {
  const [version, setVersion] = useState("");
  const [live, setLive] = useState(false);
  useEffect(() => {
    let source: EventSource;
    let retry: number | undefined;
    const connect = () => {
      source = new EventSource("/api/stream");
      source.onmessage = (e) => { setLive(true); setVersion(JSON.parse(e.data).version); };
      source.onerror = () => {
        setLive(false);
        if (source.readyState !== EventSource.CLOSED) return; // the browser is already retrying
        api("/api/me").then(
          () => { retry = window.setTimeout(connect, 5000); },
          (e: ApiError) => { if (e.status === 401) onLoggedOut(); else retry = window.setTimeout(connect, 5000); },
        );
      };
    };
    connect();
    return () => { source.close(); clearTimeout(retry); };
  }, [onLoggedOut]);
  return { version, live };
}

function Desk({ user, onLogout }: { user: string; onLogout: () => void }) {
  const start = new URLSearchParams(location.search);
  const [view, setView] = useState(start.get("view") === "numbers" ? "numbers" : "shipments");
  const [selected, setSelected] = useState<number | null>(Number(start.get("shipment")) || null);
  const [days, setDays] = useState(7);
  const { version, live } = useLive(onLogout);

  // A refresh or a shared link opens the same thing.
  useEffect(() => {
    const now = query({ view: view === "numbers" ? view : "", shipment: selected ?? "" });
    history.replaceState(null, "", now ? `/console?${now}` : "/console");
  }, [view, selected]);

  return (
    <div className="desk">
      <header className="bar">
        <h1>Dellivery <span>NDR desk</span></h1>
        <nav aria-label="Pages">
          {[["shipments", "Shipments"], ["numbers", "Numbers"]].map(([id, label]) => (
            <button key={id} aria-current={view === id ? "page" : undefined} onClick={() => setView(id)}>{label}</button>
          ))}
        </nav>
        <span className={live ? "live on" : "live"} role="status">{live ? "Live" : "Reconnecting…"}</span>
        <span className="who">{user}</span>
        <button className="quiet" onClick={() => api("/api/logout", {}).then(onLogout, onLogout)}>Log out</button>
      </header>
      {view === "numbers" ? (
        <Numbers days={days} onDays={setDays} version={version} />
      ) : (
        <>
          <Summary days={days} onDays={setDays} version={version} />
          <Shipments user={user} version={version} selected={selected} onSelect={setSelected} />
        </>
      )}
    </div>
  );
}

function Shipments({ user, version, selected, onSelect }: {
  user: string; version: string; selected: number | null; onSelect: (id: number | null) => void;
}) {
  const [group, setGroup] = useState("needs_human");
  const [filters, setFilters] = useState(NO_FILTERS);
  const [page, setPage] = useState(1);
  const [list, setList] = useState<List>();
  const [options, setOptions] = useState<{ brands: string[]; reasons: string[] }>({ brands: [], reasons: [] });
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);

  useEffect(() => { api<typeof options>("/api/filters").then(setOptions, () => {}); }, []);
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      api<List>(`/api/shipments?${query({ ...filters, group, page })}`).then(
        (l) => { if (current) { setList(l); setError(""); } },
        (e: Error) => current && setError(e.message),
      );
    }, filters.q ? 250 : 0);
    return () => { current = false; clearTimeout(timer); };
  }, [filters, group, page, version, reload]);

  const refresh = useCallback(() => setReload((n) => n + 1), []);
  const filter = (name: keyof typeof NO_FILTERS, value: string) => { setFilters({ ...filters, [name]: value }); setPage(1); };
  const filtered = Object.values(filters).some(Boolean);
  const total = Object.values(list?.counts ?? {}).reduce((a, b) => a + b, 0);
  const pages = Math.max(1, Math.ceil((list?.total ?? 0) / (list?.per_page ?? 1)));

  return (
    <div className={selected ? "work split" : "work"}>
      <section aria-label="Shipments" className="list">
        <div className="tabs" role="group" aria-label="Status">
          {Object.entries(GROUPS).map(([id, label]) => (
            <button key={id} aria-pressed={group === id} onClick={() => { setGroup(id); setPage(1); }}>
              {label} <b className={id === "needs_human" && list?.counts[id] ? "hot" : undefined}>
                {list ? (id === "all" ? total : list.counts[id] ?? 0).toLocaleString("en-IN") : "–"}
              </b>
            </button>
          ))}
        </div>
        <div className="filters">
          <input type="search" placeholder="Search AWB or customer" aria-label="Search AWB or customer" value={filters.q} maxLength={60} onChange={(e) => filter("q", e.target.value)} />
          <Pick label="Brand" value={filters.brand} onChange={(v) => filter("brand", v)} options={options.brands.map((b) => [b, b])} />
          <Pick label="Language" value={filters.language} onChange={(v) => filter("language", v)} options={Object.entries(LANGUAGES)} />
          <Pick label="Reason" value={filters.reason} onChange={(v) => filter("reason", v)} options={[...new Set([...Object.keys(REASONS), ...options.reasons])].map((r) => [r, reason(r)])} />
          <Pick label="Chats" value={filters.source} onChange={(v) => filter("source", v)} options={Object.entries(SOURCES)} />
          {filtered && <button className="quiet" onClick={() => { setFilters(NO_FILTERS); setPage(1); }}>Clear</button>}
        </div>
        {error && <p className="error" role="alert">{error}</p>}
        {!list ? <p role="status" className="empty">Loading…</p> : list.rows.length === 0 ? (
          <p className="empty">
            {filtered ? "No shipments match these filters." : group === "needs_human" ? "Nobody is waiting for a person." : "No shipments here."}
          </p>
        ) : (
          <div className="scroll">
            <table>
              <thead><tr><th>Shipment</th><th>Customer</th><th>Why it failed</th><th>Status</th><th>Updated</th></tr></thead>
              <tbody>
                {list.rows.map((r) => (
                  <tr key={r.id} className={r.id === selected ? "selected" : undefined} onClick={() => onSelect(r.id)}>
                    <td>
                      <button className="link" aria-label={`Open ${r.awb}`} onClick={(e) => { e.stopPropagation(); onSelect(r.id); }}>{r.awb}</button>
                      <small>{r.brand}</small>
                    </td>
                    <td>{r.customer_name}<small>{LANGUAGES[r.language ?? r.preferred_language ?? "unknown"]}</small></td>
                    <td>{reason(r.reason_code)}</td>
                    <td><Status row={r} user={user} /></td>
                    <td className="nowrap">{ago(r.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && (
          <div className="pages">
            <button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
            <span>Page {page} of {pages}</span>
            <button disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
          </div>
        )}
      </section>
      {selected && <Case key={selected} id={selected} user={user} version={version} onClose={() => onSelect(null)} onChange={refresh} />}
    </div>
  );
}

function Status({ row, user }: { row: Row; user: string }) {
  let detail = "";
  if (row.group === "needs_human") detail = handoff(row.handoff_reason ?? "");
  else if (row.group === "with_team") {
    detail = row.owner === user ? "You have it" : `${row.owner} has it`;
    if (row.last_sender === "customer") detail += ", customer replied";
  } else if (row.outcome) detail = OUTCOMES[row.outcome] ?? row.outcome;
  return (
    <>
      <span className={`status ${row.group}`}>{GROUPS[row.group]}</span>
      {detail && <small>{detail}</small>}
    </>
  );
}

function Pick({ label, value, onChange, options }: {
  label: string; value: string; onChange: (value: string) => void; options: string[][];
}) {
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={value ? "set" : undefined}>
      <option value="">{label}: all</option>
      {options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  );
}

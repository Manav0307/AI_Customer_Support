import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, query } from "./api";
import { Board } from "./Board";
import { Brands } from "./Brands";
import { Numbers, Period } from "./Numbers";
import { Avatar, Icon, Logo, type IconName } from "./ui";

const PAGES: { id: string; name: string; about: string; icon: IconName }[] = [
  { id: "shipments", name: "Ops Console", about: "See every failed delivery and step in when a customer needs a person", icon: "grid" },
  { id: "numbers", name: "Analytics", about: "What the agent achieves, and what it costs", icon: "chart" },
  { id: "brands", name: "Settings", about: "How the agent speaks and what it may do for each brand", icon: "sliders" },
];

export function Console() {
  const [user, setUser] = useState<string | null>();
  const [error, setError] = useState("");
  useEffect(() => {
    api<{ name: string }>("/api/me").then(
      (r) => setUser(r.name),
      (e: ApiError) => (e.status === 401 ? setUser(null) : setError(e.message)),
    );
  }, []);
  useEffect(() => { document.title = "NDR desk · Dellivery"; }, []);
  if (error || user === undefined) {
    return <main className="gate"><div className="panel"><Logo>NDR desk</Logo><p role={error ? "alert" : "status"}>{error || "Loading…"}</p></div></main>;
  }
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
    <main className="gate">
      <form className="panel" onSubmit={submit}>
        <Logo>NDR desk</Logo>
        <h1>Log in to the operations console</h1>
        <label className="field">Your name<input name="name" autoComplete="name" required minLength={2} maxLength={40} autoFocus /></label>
        <label className="field">Team password<input name="password" type="password" autoComplete="current-password" required /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button className="main wide" disabled={busy}>{busy ? "Logging in…" : "Log in"}</button>
        <small>Your name is shown next to what you do, so the team knows who has a chat.</small>
      </form>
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
  const [view, setView] = useState((PAGES.find((p) => p.id === start.get("view")) ?? PAGES[0]).id);
  const [selected, setSelected] = useState<number | null>(Number(start.get("shipment")) || null);
  const [days, setDays] = useState(7);
  const { version, live } = useLive(onLogout);
  const page = PAGES.find((p) => p.id === view)!;
  const logOut = () => api("/api/logout", {}).then(onLogout, onLogout);

  // A refresh or a shared link opens the same thing.
  useEffect(() => {
    const now = query({ view: view === "shipments" ? "" : view, shipment: selected ?? "" });
    history.replaceState(null, "", now ? `/console?${now}` : "/console");
  }, [view, selected]);

  return (
    <div className="desk">
      <aside className="side">
        <Logo />
        <nav aria-label="Pages">
          {PAGES.map((p) => (
            <button key={p.id} title={p.name} aria-current={view === p.id ? "page" : undefined} onClick={() => setView(p.id)}>
              <Icon name={p.icon} size={20} /> <span>{p.name}</span>
            </button>
          ))}
        </nav>
        <button className="log-out" title="Log out" onClick={logOut}><Icon name="logout" size={20} /> <span>Log out</span></button>
        <div className="live-box">
          <span className={live ? "live on" : "live"} role="status"><span>{live ? "Live" : "Reconnecting…"}</span></span>
          <Clock />
        </div>
      </aside>
      <div className="page">
        <header className="top">
          <div>
            <h1>{page.name}</h1>
            <p>{page.about}</p>
          </div>
          {view !== "brands" && <label className="period"><Icon name="calendar" /><Period days={days} onDays={setDays} /></label>}
          <span className="who" title={user}><Avatar name={user} /></span>
          <button className="icon-button phone-only" aria-label="Log out" onClick={logOut}><Icon name="logout" /></button>
        </header>
        {view === "brands" ? <Brands /> : view === "numbers" ? <Numbers days={days} version={version} />
          : <Board user={user} days={days} version={version} selected={selected} onSelect={setSelected} />}
      </div>
    </div>
  );
}

const clock = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit", day: "numeric", month: "short" });
function Clock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 10_000);
    return () => clearInterval(timer);
  }, []);
  return <time>{clock.format(now)}</time>;
}

import { useCallback, useEffect, useRef, useState } from "react";
import { api, query } from "./api";
import { Case } from "./Case";
import { Divider } from "./Divider";
import { GROUPS, LANGUAGES, OUTCOMES, REASONS, SOURCES, ago, duration, handoff, percent, reason } from "./labels";
import { useMetrics, type Counts, type Metrics, type Totals } from "./Numbers";
import { Empty, Icon, Loading, type IconName } from "./ui";

type Row = {
  id: number; awb: string; brand: string; reason_code: string; customer_name: string;
  outcome: string | null; handoff_reason: string | null; owner: string | null;
  group: string; updated_at: string; last_sender: string | null;
};
type List = { rows: Row[]; counts: Record<string, number>; total: number; page: number; per_page: number };
const NO_FILTERS = { brand: "", language: "", reason: "", source: "", q: "" };
const WIDE = "(min-width: 76rem)"; // the same width as in styles.css

/** The main page: key numbers, the live list, two trends, and one open shipment on the right. */
export function Board({ user, days, version, selected, onSelect }: {
  user: string; days: number; version: string; selected: number | null; onSelect: (id: number | null) => void;
}) {
  const { data, error } = useMetrics(days, version);
  const [changed, setChanged] = useState(0);
  const refresh = useCallback(() => setChanged((n) => n + 1), []);
  return (
    <main className="board">
      <Tiles data={data} error={error} />
      <Shipments user={user} version={`${version}/${changed}`} selected={selected} onSelect={onSelect} />
      <Trend data={data} />
      <TimeToResolve data={data} />
      <Divider />
      {selected ? <Case key={selected} id={selected} user={user} version={version} onClose={() => onSelect(null)} onChange={refresh} /> : (
        <aside className="case"><Empty icon="chat"><p>Choose a shipment to see its conversation.</p></Empty></aside>
      )}
    </main>
  );
}

const rate = (c: Counts) => (c.contacted ? (100 * c.rescued) / c.contacted : 0);

function Tiles({ data, error }: { data?: Metrics; error: string }) {
  if (error) return <p className="error tiles-row" role="alert">{error}</p>;
  const c = data?.current;
  const tiles: [string, IconName, string, string, (t: Totals) => number, boolean?][] = [
    ["failed", "truck", "Total NDRs", "Deliveries that failed in this period", (t) => t.failed],
    ["contacted", "chat", "Contacted", "We sent the customer a message", (t) => t.contacted],
    ["resolved", "done", "Resolved", "An outcome is saved in the TMS, including returns", (t) => t.resolved],
    ["pending", "wait", "Pending", "Contacted, but nothing is saved yet. Closed chats are not counted.", (t) => t.pending],
    ["rate", "shield", "Rescue rate", "Of the customers contacted: a fix is saved and the parcel is not going back", rate, true],
  ];
  return (
    <dl className="tiles-row">
      {tiles.map(([id, icon, name, meaning, read, isRate]) => (
        <div key={id} className={`tile ${id}`} title={meaning}>
          <Icon name={icon} size={34} />
          <dt>{name}</dt>
          <dd className="value">{!c ? "–" : isRate ? percent(c.rescued, c.contacted) : read(c).toLocaleString("en-IN")}</dd>
          <dd className="versus">{data && <Versus now={read(data.current)} before={data.previous && read(data.previous)} points={isRate} />}</dd>
        </div>
      ))}
    </dl>
  );
}

function Versus({ now, before, points, lowerIsBetter }: { now: number; before: number | null; points?: boolean; lowerIsBetter?: boolean }) {
  if (before === null || (!points && before === 0)) return <>No earlier data yet</>;
  const change = Math.round(points ? now - before : (100 * (now - before)) / before);
  if (!change) return <>Same as the period before</>;
  const good = lowerIsBetter === undefined ? "" : change < 0 === lowerIsBetter ? "good" : "bad";
  return <><b className={good}>{change > 0 ? "↑" : "↓"} {Math.abs(change)}{points ? " points" : "%"}</b> vs the period before</>;
}

function Shipments({ user, version, selected, onSelect }: {
  user: string; version: string; selected: number | null; onSelect: (id: number | null) => void;
}) {
  const [group, setGroup] = useState("all");
  const [filters, setFilters] = useState(NO_FILTERS);
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const [list, setList] = useState<List>();
  const [options, setOptions] = useState<{ brands: string[]; reasons: string[] }>({ brands: [], reasons: [] });
  const [error, setError] = useState("");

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
  }, [filters, group, page, version]);

  // Beside the list there is room for a shipment, so open the latest one once.
  const opened = useRef(selected !== null);
  useEffect(() => {
    if (opened.current || !list?.rows.length) return;
    opened.current = true;
    if (matchMedia(WIDE).matches) onSelect(list.rows[0].id);
  }, [list, onSelect]);

  const filter = (name: keyof typeof NO_FILTERS, value: string) => { setFilters({ ...filters, [name]: value }); setPage(1); };
  const show = (name: string) => { setGroup(name || "all"); setPage(1); };
  const used = Object.values(filters).filter(Boolean).length + (group === "all" ? 0 : 1);
  const waiting = list?.counts.needs_human ?? 0;
  const pages = Math.max(1, Math.ceil((list?.total ?? 0) / (list?.per_page ?? 1)));
  const groups = Object.entries(GROUPS).filter(([id]) => id !== "all");

  return (
    <section className="card shipments" aria-labelledby="live">
      <header>
        <h2 id="live"><Icon name="list" size={22} /> Live shipments</h2>
        {waiting > 0 && (
          <button className="waiting" aria-pressed={group === "needs_human"} onClick={() => show(group === "needs_human" ? "all" : "needs_human")}>
            <b>{waiting}</b> need{waiting === 1 ? "s" : ""} a person
          </button>
        )}
        <button className="quiet" aria-expanded={open} onClick={() => setOpen(!open)}><Icon name="filter" size={17} /> Filter{used > 0 && <b className="used">{used}</b>}</button>
      </header>
      {open && (
        <div className="filters">
          <label className="search"><Icon name="search" size={16} /><input type="search" placeholder="Search AWB or customer" aria-label="Search AWB or customer" value={filters.q} maxLength={60} onChange={(e) => filter("q", e.target.value)} /></label>
          <Pick label="Status" value={group === "all" ? "" : group} onChange={show} options={groups.map(([id, name]) => [id, `${name} (${(list?.counts[id] ?? 0).toLocaleString("en-IN")})`])} />
          <Pick label="Brand" value={filters.brand} onChange={(v) => filter("brand", v)} options={options.brands.map((b) => [b, b])} />
          <Pick label="Language" value={filters.language} onChange={(v) => filter("language", v)} options={Object.entries(LANGUAGES)} />
          <Pick label="Reason" value={filters.reason} onChange={(v) => filter("reason", v)} options={[...new Set([...Object.keys(REASONS), ...options.reasons])].map((r) => [r, reason(r)])} />
          <Pick label="Chats" value={filters.source} onChange={(v) => filter("source", v)} options={Object.entries(SOURCES)} />
          {used > 0 && <button className="quiet" onClick={() => { setFilters(NO_FILTERS); show("all"); }}>Clear</button>}
        </div>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      <div className="scroll">
        {!list ? <Loading rows={7} /> : list.rows.length === 0 ? (
          <Empty icon={used ? "search" : "box"}><p>{used ? "No shipments match these filters." : "No shipments yet."}</p></Empty>
        ) : (
          <table className="cards">
            <thead><tr><th>AWB</th><th>Customer</th><th className="why">Reason</th><th>Status</th><th className="when">Last update</th><th>Action</th></tr></thead>
            <tbody>
              {list.rows.map((r) => (
                <tr key={r.id} className={r.id === selected ? "selected" : undefined} onClick={() => onSelect(r.id)}>
                  <td className="awb" title={r.brand}>{r.awb}</td>
                  <td>{r.customer_name}</td>
                  <td className="why"><span className={`reason ${r.reason_code}`}>{reason(r.reason_code)}</span></td>
                  <td><Status row={r} user={user} /></td>
                  <td className="when">{ago(r.updated_at)}</td>
                  <td><button className="view" aria-label={`View ${r.awb}`} onClick={(e) => { e.stopPropagation(); onSelect(r.id); }}>View</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      {pages > 1 && (
        <div className="pages">
          <button disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</button>
          <span>Page {page} of {pages}</span>
          <button disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</button>
        </div>
      )}
    </section>
  );
}

function Status({ row, user }: { row: Row; user: string }) {
  let detail = "";
  if (row.group === "needs_human") detail = handoff(row.handoff_reason ?? "");
  else if (row.group === "with_team") detail = row.owner === user ? "You have it" : `${row.owner} has it`;
  else if (row.outcome) detail = OUTCOMES[row.outcome] ?? row.outcome;
  const replied = row.group === "with_team" && row.last_sender === "customer";
  return <span className={`status ${row.group}`} title={detail || undefined}>{replied ? "Customer replied" : GROUPS[row.group]}</span>;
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

// Trends

type Step = Metrics["trend"][number] & { name: string; short: string };
const inIndia = (options: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-IN", { ...options, timeZone: "Asia/Kolkata" });
const hour = inIndia({ hour: "numeric" });
const day = inIndia({ day: "numeric", month: "short" });

/** Every hour or day of the period, including the quiet ones the server leaves out. */
function steps({ days, trend }: Metrics): Step[] {
  const found = new Map(trend.map((t) => [t.at, t]));
  const length = days === 1 ? 3600e3 : 86400e3;
  const count = days === 1 ? 24 : days;
  return Array.from({ length: count + 1 }, (_, i) => {
    const time = Date.now() - (count - i) * length;
    const india = new Date(time + 5.5 * 3600e3).toISOString();
    const at = days === 1 ? india.slice(0, 13).replace("T", " ") : `${india.slice(0, 10)} 00`;
    const short = days === 1 ? hour.format(time) : day.format(time);
    return {
      ...(found.get(at) ?? { at, failed: 0, contacted: 0, resolved: 0, rescued: 0, seconds: null }),
      short, name: days === 1 ? `${day.format(time)}, ${short}` : short,
    };
  });
}

function useSize() {
  const ref = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  useEffect(() => {
    if (!ref.current) return;
    const watch = new ResizeObserver(([e]) => setSize({ width: e.contentRect.width, height: e.contentRect.height }));
    watch.observe(ref.current);
    return () => watch.disconnect();
  }, []);
  return { ref, ...size };
}

function Trend({ data }: { data?: Metrics }) {
  const { ref, width, height } = useSize();
  const [active, setActive] = useState<number>();
  const all = data ? steps(data) : [];
  const known = all.map((s, i) => ({ ...s, i })).filter((s) => s.contacted > 0);
  const average = data ? rate(data.current) : 0;
  const x = (i: number) => 42 + (i * (width - 66)) / Math.max(1, all.length - 1);
  const y = (value: number) => 12 + ((100 - value) * (height - 40)) / 100;
  const shown = known.find((s) => s.i === active) ?? known.at(-1);
  // A gap in the line means nobody was contacted, which is not the same as 0%.
  const line = known.map((s, n) => `${n && known[n - 1].i === s.i - 1 ? "L" : "M"}${x(s.i)} ${y(rate(s))}`).join("");
  const every = Math.ceil(all.length / Math.max(2, Math.floor(width / 75)));
  return (
    <section className="card trend" aria-labelledby="trend">
      <header>
        <h2 id="trend"><Icon name="chart" size={20} /> Resolution trends</h2>
        <p className="legend"><i className="dot" /> Rescue rate <i className="dash" /> Average {known.length > 0 && `${Math.round(average)}%`}</p>
      </header>
      <div className="line-chart" ref={ref} onMouseLeave={() => setActive(undefined)}>
        {data && known.length === 0 && <p className="empty">Nobody was contacted in this period.</p>}
        {width > 0 && known.length > 0 && (
          <>
            <svg width={width} height={height} aria-hidden="true">
              {[0, 25, 50, 75, 100].map((v) => (
                <g key={v}><line className="rule" x1={42} x2={width - 12} y1={y(v)} y2={y(v)} /><text x={34} y={y(v) + 4} textAnchor="end">{v}%</text></g>
              ))}
              {all.map((s, i) => i % every === 0 && <text key={s.at} x={x(i)} y={height - 6} textAnchor="middle">{s.short}</text>)}
              <line className="average" x1={42} x2={width - 12} y1={y(average)} y2={y(average)} />
              <path className="rate" d={line} />
              {known.map((s) => <circle key={s.at} className={s === shown ? "on" : undefined} cx={x(s.i)} cy={y(rate(s))} r={s === shown ? 6 : 4} />)}
            </svg>
            {known.map((s) => (
              <button key={s.at} className="hit" style={{ left: x(s.i) - 12, width: 24 }} onMouseEnter={() => setActive(s.i)} onFocus={() => setActive(s.i)} onBlur={() => setActive(undefined)}
                aria-label={`${s.name}: ${percent(s.rescued, s.contacted)} rescued, ${s.rescued} of ${s.contacted}`} />
            ))}
            {shown && (
              <p className="point" style={{ left: Math.min(Math.max(x(shown.i), 75), width - 75), top: y(rate(shown)) < 62 ? y(rate(shown)) + 12 : 0 }}>
                <b>{percent(shown.rescued, shown.contacted)}</b> {shown.name}<br />{shown.rescued} of {shown.contacted} contacted
              </p>
            )}
          </>
        )}
      </div>
    </section>
  );
}

function TimeToResolve({ data }: { data?: Metrics }) {
  const all = data ? steps(data) : [];
  const most = Math.max(0.001, ...all.map((s) => s.seconds ?? 0));
  const now = data?.current.seconds_from_failure ?? null;
  const before = data?.previous?.seconds_from_failure ?? null;
  return (
    <section className="card time" aria-labelledby="time">
      <h2 id="time"><Icon name="history" size={20} /> Time to resolve</h2>
      <div className="big">
        <div>
          <p className="value">{duration(now)}</p>
          <p className="versus">{now !== null && before ? <Versus now={now} before={before} lowerIsBetter /> : "Median, from failure to saved fix"}</p>
        </div>
        <span className="round"><Icon name="timer" size={34} /></span>
      </div>
      <div className="bars" role="img" aria-label="Median time to resolve over the period">
        {all.map((s) => (
          <span key={s.at} title={`${s.name}: ${s.seconds === null ? "nothing resolved" : duration(s.seconds)}`}>
            {s.seconds !== null && <i style={{ height: `${Math.max(6, (100 * s.seconds) / most)}%` }} />}
          </span>
        ))}
      </div>
    </section>
  );
}

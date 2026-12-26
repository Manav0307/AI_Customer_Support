import { useEffect, useState } from "react";
import { api, query } from "./api";
import { Loading } from "./ui";
import { SOURCES, ago, duration, fullDay, percent, reason, rupees } from "./labels";

export type Counts = { failed: number; contacted: number; resolved: number; rescued: number };
export type Totals = Counts & {
  pending: number; opted_out: number; contacted_in_time: number; seconds_from_failure: number | null; seconds_from_contact: number | null;
};
export type Metrics = {
  days: number; current: Totals; previous: Totals | null;
  trend: (Counts & { at: string; seconds: number | null })[];
  by_day: (Counts & { day: string })[]; by_reason: (Counts & { reason_code: string })[];
  cost: {
    messages: number; ai: number; desk: number; per_rescue: number | null; per_rescue_with_desk: number | null;
    hosting_a_month: number;
  };
  tms_changes: { waiting: number; refused: number };
};
const PERIODS = [[1, "Last 24 hours"], [7, "Last 7 days"], [30, "Last 30 days"]] as const;

export function useMetrics(days: number, version: string, source = "") {
  const [data, setData] = useState<Metrics>();
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    api<Metrics>(`/api/metrics?${query({ days, source })}`).then(
      (m) => { if (current) { setData(m); setError(""); } },
      (e: Error) => current && setError(e.message),
    );
    return () => { current = false; };
  }, [days, version, source]);
  return { data, error };
}

export function Period({ days, onDays }: { days: number; onDays: (days: number) => void }) {
  return (
    <select aria-label="Period" value={days} onChange={(e) => onDays(Number(e.target.value))}>
      {PERIODS.map(([n, label]) => <option key={n} value={n}>{label}</option>)}
    </select>
  );
}

export function Numbers({ days, version }: { days: number; version: string }) {
  const [source, setSource] = useState("");
  const { data, error } = useMetrics(days, version, source);
  if (!data) return error ? <p className="error" role="alert">{error}</p> : <Loading rows={5} />;
  const { current: c, previous: p } = data;
  const rate = (t: Counts) => (t.contacted ? (100 * t.rescued) / t.contacted : 0);
  const versus = (now: number, before: number, unit = "") => {
    const change = Math.round(now - before);
    return change ? `${change > 0 ? "+" : "−"}${Math.abs(change)}${unit} vs the period before` : "Same as the period before";
  };
  const tiles: [string, string, string, string][] = [
    ["Failed deliveries", c.failed.toLocaleString("en-IN"), "All deliveries that failed in this period", p ? versus(c.failed, p.failed) : ""],
    ["Contacted", c.contacted.toLocaleString("en-IN"), `We sent a message. ${percent(c.contacted_in_time, c.contacted)} within 30 minutes of the failure`, p ? versus(c.contacted, p.contacted) : ""],
    ["Resolved", c.resolved.toLocaleString("en-IN"), "An outcome is saved in the TMS, including returns", p ? versus(c.resolved, p.resolved) : ""],
    ["Rescued", percent(c.rescued, c.contacted), `${c.rescued} of ${c.contacted} contacted: a fix is saved and the parcel is not going back`, p ? versus(rate(c), rate(p), " points") : ""],
    ["Cost per rescue", rupees(data.cost.per_rescue), `Messages ${rupees(data.cost.messages)} and AI ${rupees(data.cost.ai)} for all chats, at paid prices. With the team's time: ${rupees(data.cost.per_rescue_with_desk)}`, ""],
    ["Time to resolve", duration(c.seconds_from_failure), `Median, from failed delivery to saved outcome. From our first message: ${duration(c.seconds_from_contact)}`, ""],
  ];
  return (
    <main className="numbers">
      <div className="filters">
        <select aria-label="Chats" value={source} onChange={(e) => setSource(e.target.value)}>
          <option value="">Chats: all, including demo and test</option>
          {Object.entries(SOURCES).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <dl className="tiles">
        {tiles.map(([name, value, meaning, change]) => (
          <div key={name}><dt>{name}</dt><dd className="value">{value}</dd><dd>{meaning}</dd>{change && <dd className="change">{change}</dd>}</div>
        ))}
      </dl>
      <div className="charts">
        <ByDay rows={data.by_day} days={days} />
        <ByReason rows={data.by_reason} />
      </div>
      <Connection version={version} />
      <p className="foot">
        Opted out: {c.opted_out}. TMS changes still being saved: {data.tms_changes.waiting}. Refused by the TMS or stopped by our check: {data.tms_changes.refused}.
        Rescued means a fix is saved, not that the parcel has arrived. Days are in Indian time.
        Today we use free plans, so nothing is billed. Paid hosting would add about ₹{Math.round(data.cost.hosting_a_month).toLocaleString("en-IN")} a month at any volume. The team's time is our estimate: 5 minutes per chat passed on.
      </p>
    </main>
  );
}

type Link = { registered_at: string | null; last_event_at: string | null; waiting: number; by_webhook: number; by_polling: number };

/** How we hear about failed deliveries, and how many the webhook missed. */
function Connection({ version }: { version: string }) {
  const [link, setLink] = useState<Link>();
  useEffect(() => {
    let current = true;
    api<Link>("/api/connection").then((l) => current && setLink(l), () => {});
    return () => { current = false; };
  }, [version]);
  if (!link) return null;
  return (
    <section className="chart connection" aria-labelledby="connection">
      <h2 id="connection">How new failed deliveries reach us</h2>
      <p>
        {link.registered_at ? "The TMS calls our webhook. Polling every 5 minutes finds what it drops." : "The webhook is not registered, so we poll every minute."}
        {link.registered_at && ` Last webhook: ${link.last_event_at ? ago(link.last_event_at) : "none yet"}.`}
      </p>
      <p>Last 24 hours: <strong>{link.by_webhook}</strong> by webhook, <strong>{link.by_polling}</strong> found only by polling{link.waiting > 0 && `, ${link.waiting} being processed`}.</p>
    </section>
  );
}

/** Contacted customers per day of failure, split into rescued and the rest. */
function ByDay({ rows, days }: { rows: Metrics["by_day"]; days: number }) {
  const [active, setActive] = useState<string>();
  const found = new Map(rows.map((r) => [r.day, r]));
  const india = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" });
  const all = Array.from({ length: days + 1 }, (_, i) => {
    const day = india.format(Date.now() - (days - i) * 86400000);
    return found.get(day) ?? { day, failed: 0, contacted: 0, resolved: 0, rescued: 0 };
  });
  const most = Math.max(...all.map((r) => r.contacted));
  const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000].find((s) => s * 4 >= most) ?? 10000;
  const ticks = Array.from({ length: Math.max(1, Math.ceil(most / step)) + 1 }, (_, i) => i * step);
  const top = ticks[ticks.length - 1];
  const shown = all.find((r) => r.day === active);
  const every = Math.ceil(all.length / 8);
  return (
    <section className="chart" aria-labelledby="by-day">
      <h2 id="by-day">Contacted customers, by day the delivery failed</h2>
      {most === 0 ? <p className="empty">Nobody was contacted in this period.</p> : (
        <>
          <p className="legend"><i className="rescued" /> Rescued <i className="rest" /> Not rescued</p>
          <div className="plot" onMouseLeave={() => setActive(undefined)}>
            {ticks.map((t) => <span key={t} className="grid" style={{ bottom: `${(100 * t) / top}%` }}><b>{t.toLocaleString("en-IN")}</b></span>)}
            <div className="columns">
              {all.map((r, i) => (
                <div key={r.day} className="column" tabIndex={0} onMouseEnter={() => setActive(r.day)} onFocus={() => setActive(r.day)} onBlur={() => setActive(undefined)}
                  aria-label={`${fullDay(r.day)}: ${r.contacted} contacted, ${r.rescued} rescued`}>
                  {r.contacted > r.rescued && <span className="rest" style={{ height: `${(100 * (r.contacted - r.rescued)) / top}%` }} />}
                  {r.rescued > 0 && <span className={r.contacted === r.rescued ? "rescued cap" : "rescued"} style={{ height: `${(100 * r.rescued) / top}%` }} />}
                  {i % every === 0 && <em>{fullDay(r.day).replace(/^\w+, /, "")}</em>}
                  {shown === r && (
                    <div className={i > all.length / 2 ? "tip left" : "tip"} role="presentation">
                      <strong>{fullDay(r.day)}</strong>
                      <span>{r.contacted} contacted</span>
                      <span>{r.rescued} rescued ({percent(r.rescued, r.contacted)})</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
          <details>
            <summary>Show as a table</summary>
            <table>
              <thead><tr><th>Day</th><th>Failed</th><th>Contacted</th><th>Resolved</th><th>Rescued</th></tr></thead>
              <tbody>{all.map((r) => <tr key={r.day}><td>{fullDay(r.day)}</td><td>{r.failed}</td><td>{r.contacted}</td><td>{r.resolved}</td><td>{r.rescued}</td></tr>)}</tbody>
            </table>
          </details>
        </>
      )}
    </section>
  );
}

function ByReason({ rows }: { rows: Metrics["by_reason"] }) {
  return (
    <section className="chart" aria-labelledby="by-reason">
      <h2 id="by-reason">Rescued, by why the delivery failed</h2>
      <table>
        <thead><tr><th>Reason</th><th>Contacted</th><th>Rescued</th><th aria-label="Share rescued" /></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.reason_code}>
              <td>{reason(r.reason_code)}</td>
              <td>{r.contacted}</td>
              <td>{percent(r.rescued, r.contacted)}</td>
              <td className="meter"><span title={`${r.rescued} of ${r.contacted} rescued`}><i style={{ width: `${r.contacted ? (100 * r.rescued) / r.contacted : 0}%` }} /></span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

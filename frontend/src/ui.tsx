import { Component, type ReactNode } from "react";

// Drawn on a 24 by 24 grid with one line width, so all icons match.
const ICONS = {
  box: "M3 7.5 12 3l9 4.5v9L12 21l-9-4.5zM3 7.5l9 4.5 9-4.5M12 12v9",
  chart: "M4 20h16M7 20v-7M12 20V5M17 20v-10",
  sliders: "M4 7h9M19 7h1M4 17h1M11 17h9M16 4.5v5M8 14.5v5",
  logout: "M14 4H6v16h8M10 12h11M17 8l4 4-4 4",
  close: "M6 6l12 12M18 6 6 18",
  search: "M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.5 15.5 20 20",
  calendar: "M4 6h16v14H4zM4 10.5h16M8.5 3.5V8M15.5 3.5V8",
  pin: "M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z",
  card: "M3 6h18v12H3zM3 10.5h18M7 14.5h4",
  back: "M9 7 4 12l5 5M4 12h11a5 5 0 0 1 0 10h-1",
  person: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5a7.5 7.5 0 0 1 15 0",
  phone: "M6 3.5h3.5l1.5 4.5-2 1.5a11 11 0 0 0 5.5 5.5l1.5-2 4.5 1.5V18a2.5 2.5 0 0 1-2.5 2.5A15.5 15.5 0 0 1 3.5 6 2.5 2.5 0 0 1 6 3.5z",
  history: "M4 12a8 8 0 1 0 2.5-5.800M4 4v4.5h4.5M12 8v4.5l3 1.5",
  chat: "M4 5h16v11h-9l-4.5 4v-4H4z",
  check: "M5 12.5l4.5 4.5L19 7.5",
  arrow: "M5 12h14M13 6l6 6-6 6",
  grid: "M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z",
  truck: "M2.5 6h11v10.5h-11zM13.5 9.5h4l3.5 3.5v3.5h-7.5M7 19.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4z",
  done: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8 12.5l2.800 2.800L16 9.5",
  wait: "M4.5 10a8 8 0 0 1 14-3l1.5 1.5M20 4v4.5h-4.5M19.5 14a8 8 0 0 1-14 3L4 15.5M4 20v-4.5h4.5",
  shield: "M12 3l7.5 3v5.5c0 4.5-3 8-7.5 9.5-4.5-1.5-7.5-5-7.5-9.5V6zM8.5 12l2.5 2.5 4.5-5",
  filter: "M4 5h16l-6.200 7.5V19l-3.600-2v-4.5z",
  list: "M8.5 6H20M8.5 12H20M8.5 18H20M4 6h.5M4 12h.5M4 18h.5",
  timer: "M12 21a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15zM12 13.5V9.5M9.5 3h5M18 6.5l1.5 1.5",
  bot: "M5 9h14v10H5zM12 9V5M12 5a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM9 13.5v1M15 13.5v1M2.5 13v3M21.5 13v3",
  send: "M4 11.5 20 4l-5 16-3.5-6.5zM11.5 13.5 20 4",
  refuse: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM6 6l12 12",
} as const;
export type IconName = keyof typeof ICONS;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" width={size} height={size} aria-hidden="true" fill="none"
      stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      <path d={ICONS[name]} />
    </svg>
  );
}

export function Logo({ children }: { children?: ReactNode }) {
  return (
    <span className="logo">
      <img src="/favicon.svg" alt="" width="30" height="30" />
      <span>Dellivery {children && <small>{children}</small>}</span>
    </span>
  );
}

/** Initials on a colour that always stays the same for one name. */
export function Avatar({ name }: { name: string }) {
  const letters = name.trim().split(/\s+/).map((w) => [...w][0] ?? "");
  const colour = [...name].reduce((sum, c) => sum + c.codePointAt(0)!, 0) % 6;
  return <span className={`avatar c${colour}`} aria-hidden="true">{(letters[0] + (letters.length > 1 ? letters.at(-1) : "")).toUpperCase()}</span>;
}

/** Grey rows in the shape of what is coming. */
export function Loading({ rows = 6 }: { rows?: number }) {
  return (
    <div className="loading" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <span key={i} />)}
    </div>
  );
}

export function Empty({ icon, children }: { icon: IconName; children: ReactNode }) {
  return <div className="empty"><span className="empty-icon"><Icon name={icon} size={24} /></span>{children}</div>;
}

/** If a page breaks, say so. Without this, React leaves a blank screen. */
export class Guard extends Component<{ children: ReactNode }, { broken: boolean }> {
  state = { broken: false };
  static getDerivedStateFromError() {
    return { broken: true };
  }
  render() {
    if (!this.state.broken) return this.props.children;
    return (
      <main className="gate">
        <div className="panel">
          <Logo />
          <p role="alert">This page stopped working. Nothing you sent is lost.</p>
          <button className="main" onClick={() => location.reload()}>Reload the page</button>
        </div>
      </main>
    );
  }
}

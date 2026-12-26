import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";

const SAVED = "panel-width";
const SMALLEST = 320;
const LIST = 540; // what the shipment list always keeps

/** Drag it, or use the arrow keys, to share the width between the list and the open shipment. */
export function Divider() {
  const bar = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState<number | null>(() => Number(read()) || null);
  const [most, setMost] = useState(900);
  const start = useRef<{ x: number; width: number; now?: number }>(null);

  useEffect(() => {
    const board = bar.current!.parentElement!;
    const watch = new ResizeObserver(([e]) => setMost(Math.max(SMALLEST, Math.floor(e.contentRect.width - LIST))));
    watch.observe(board);
    return () => watch.disconnect();
  }, []);

  // A smaller window limits the panel, but does not forget the chosen width.
  useEffect(() => {
    const board = bar.current!.parentElement!;
    if (width) board.style.setProperty("--panel", `${Math.min(width, most)}px`);
    else board.style.removeProperty("--panel");
  }, [width, most]);

  const now = () => bar.current!.parentElement!.querySelector<HTMLElement>(".case")!.offsetWidth;
  const choose = (wanted: number) => {
    const next = Math.round(Math.min(Math.max(wanted, SMALLEST), most));
    setWidth(next);
    return next;
  };

  function grab(e: PointerEvent<HTMLDivElement>) {
    if (e.button !== 0) return;
    e.preventDefault(); // otherwise dragging selects text
    e.currentTarget.focus({ preventScroll: true });
    e.currentTarget.setPointerCapture(e.pointerId);
    start.current = { x: e.clientX, width: now() };
  }
  function move(e: PointerEvent) {
    if (start.current) start.current.now = choose(start.current.width + start.current.x - e.clientX);
  }
  function release() {
    if (start.current?.now) save(String(start.current.now));
    start.current = null;
  }
  function press(e: KeyboardEvent) {
    const wanted = { ArrowLeft: now() + 24, ArrowRight: now() - 24, Home: most, End: SMALLEST }[e.key];
    if (wanted === undefined) return;
    e.preventDefault();
    save(String(choose(wanted)));
  }
  function reset() {
    setWidth(null);
    save("");
  }

  return (
    <div ref={bar} className="divider" role="separator" tabIndex={0} aria-orientation="vertical" aria-label="Width of the conversation"
      aria-valuemin={SMALLEST} aria-valuemax={most} aria-valuenow={Math.min(width ?? 368, most)}
      title="Drag to change the width. Double-click to reset."
      onPointerDown={grab} onPointerMove={move} onPointerUp={release} onLostPointerCapture={release} onDoubleClick={reset} onKeyDown={press} />
  );
}

// Private windows can refuse storage; then the width simply is not remembered.
function read() {
  try { return localStorage.getItem(SAVED); } catch { return null; }
}
function save(value: string) {
  try { localStorage.setItem(SAVED, value); } catch { /* see above */ }
}

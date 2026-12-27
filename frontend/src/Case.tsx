import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, api } from "./api";
import { GROUPS, LANGUAGES, OUTCOMES, SOURCES, atTime, fullDay, handoff, reason } from "./labels";
import { Steps, type Entry } from "./Timeline";
import { Avatar, Empty, Icon, Loading } from "./ui";

type Booking = { date: string; slot: string };
type Shipment = {
  id: number; awb: string; brand: string; items: string[]; reason_code: string; courier_remark: string;
  attempt_no: number; attempted_at: string; cod_amount: number; paid_online: boolean;
  customer_name: string; phone_ending: string; address: Record<string, string>; address_corrected: boolean;
  booking: Booking | "return" | null; tms_pending: boolean; read_only: boolean; timeline: Entry[];
  conversation: null | {
    id: string; state: string; language: string; source: string; owner: string | null; outcome: string | null;
    handoff_reason: string | null; customer_link: string;
    messages: { id: number; sender: string; text: string; at: string }[];
  };
};
type Slots = { date: string; slots: string[] }[];
type Result = { status: string; error_code: string | null };

export function Case({ id, user, version, onClose, onChange }: {
  id: number; user: string; version: string; onClose: () => void; onChange: () => void;
}) {
  const [data, setData] = useState<Shipment>();
  const [tab, setTab] = useState<"chat" | "details">("chat");
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [ask, setAsk] = useState<{ text: string; button: string; run: () => void }>();
  const [form, setForm] = useState<"" | "slot" | "address">("");

  const load = useCallback(
    () => api<Shipment>(`/api/shipments/${id}`).then(setData, (e: Error) => setError(e.message)),
    [id],
  );
  useEffect(() => { load(); }, [load, version]);

  /** Runs one step, shows its result and reloads. Resolves to true if it worked. */
  async function run(step: () => Promise<unknown>, onRefused?: (e: ApiError) => boolean): Promise<boolean> {
    setBusy(true);
    setError("");
    setNote("");
    setAsk(undefined);
    try {
      await step();
      return true;
    } catch (e) {
      if (!onRefused?.(e as ApiError)) setError((e as Error).message);
      return false;
    } finally {
      await load();
      onChange();
      setBusy(false);
    }
  }

  if (!data) return <aside className="case open">{error ? <p className="error" role="alert">{error}</p> : <Loading />}</aside>;
  const chat = data.conversation;
  const mine = chat?.state === "human_active" && chat.owner === user;
  const step = (name: string, body: object = {}) => api<Result>(`/api/conversations/${chat!.id}/${name}`, body);

  const takeOver = (force = false) =>
    run(() => step("takeover", { force }), (e) => {
      if (e.code !== "owned") return false;
      setAsk({ text: `${e.message} Take it from them?`, button: "Take over anyway", run: () => takeOver(true) });
      return true;
    });

  function change(body: object, sure = false): Promise<boolean> {
    return run(async () => {
      const result = await step("changes", { ...body, ...(sure ? { change_booking: true } : {}) });
      setForm("");
      if (result.status === "succeeded") setNote("Saved in the TMS. The customer has been told.");
      else if (result.status === "pending") setNote("The TMS is slow. We keep trying and tell the customer once it is saved.");
      else if (result.error_code === "SHIPMENT_CHANGED") throw new Error("Not saved: someone changed this shipment in the TMS. See Shipment details.");
      else if (result.error_code === "NOT_FOUND") throw new Error("Not saved: the TMS does not know this shipment.");
      else throw new Error(`Not saved: the TMS refused it (${result.error_code}).`);
    }, (e) => {
      if (e.code !== "booked") return false;
      setAsk({ text: e.message, button: "Change it anyway", run: () => change(body, true) });
      return true;
    });
  }

  return (
    <aside className="case open" aria-label={`Shipment ${data.awb}`}>
      <div className="case-tabs" role="group" aria-label="Shipment">
        <button aria-pressed={tab === "chat"} onClick={() => setTab("chat")}><Icon name="chat" size={20} /> Conversation</button>
        <button aria-pressed={tab === "details"} onClick={() => setTab("details")}><Icon name="box" size={20} /> Shipment details</button>
        <button className="icon-button close" aria-label="Close" onClick={onClose}><Icon name="close" /></button>
      </div>
      <header>
        <h2>AWB: {data.awb}</h2>
        <Badge state={chat?.state} />
        <p>Customer: <b>{data.customer_name}</b> <i /> Reason: <b>{reason(data.reason_code)}</b></p>
      </header>
      <Situation data={data} user={user} />
      {tab === "chat" && (chat ? <Messages data={data} messages={chat.messages} onMore={() => setTab("details")} /> : (
        <Empty icon="chat">
          <p>We have not contacted this customer yet.</p>
          {!data.read_only && <button className="main" disabled={busy} onClick={() => run(() => api(`/api/shipments/${id}/contact`, {}))}>Start chat</button>}
        </Empty>
      ))}
      {tab === "details" && (
        <div className="details-tab">
          <Details data={data} onReveal={load} />
          <h3>Every step</h3>
          <Steps entries={data.timeline} />
        </div>
      )}

      <footer>
        {error && <p className="error" role="alert">{error}</p>}
        {note && <p className="note" role="status">{note}</p>}
        {ask && (
          <div className="ask" role="alertdialog" aria-label="Please confirm">
            <p>{ask.text}</p>
            <button className="main" disabled={busy} onClick={ask.run}>{ask.button}</button>
            <button onClick={() => setAsk(undefined)}>Cancel</button>
          </div>
        )}
        {mine && !ask && (
          <>
            {form === "slot" && <SlotForm busy={busy} onCancel={() => setForm("")} onSave={change} />}
            {form === "address" && <AddressForm address={data.address} busy={busy} onCancel={() => setForm("")} onSave={change} />}
            {!form && (
              <>
                <ReplyBox busy={busy} onSend={(text) => run(() => step("messages", { text }))} />
                <div className="actions" role="group" aria-label="Change the shipment">
                  <button disabled={busy} onClick={() => setForm("slot")}><Icon name="calendar" size={16} /> Book a slot</button>
                  <button disabled={busy} onClick={() => setForm("address")}><Icon name="pin" size={16} /> Fix address</button>
                  <button disabled={busy || data.paid_online} onClick={() => setAsk({
                    text: `Switch to online payment and send ${data.customer_name} the link? This cannot be switched back to cash.`,
                    button: "Send link", run: () => change({ action: "payment-mode" }),
                  })}><Icon name="card" size={16} /> Send payment link</button>
                  <button disabled={busy} onClick={() => setAsk({
                    text: "Send this parcel back to the seller? This cannot be undone here.",
                    button: "Return parcel", run: () => change({ action: "rto" }),
                  })}><Icon name="back" size={16} /> Return parcel</button>
                </div>
                <div className="actions end">
                  <button disabled={busy} onClick={() => run(() => step("handback"))}>Hand back to agent</button>
                  <button disabled={busy} onClick={() => run(() => step("finish"))}>Finish chat</button>
                </div>
              </>
            )}
          </>
        )}
        {data.read_only && <p className="note">Guests can only look at this one. Open a demo chat to take over and reply.</p>}
        {chat && !data.read_only && !mine && !ask && chat.state !== "opted_out" && (
          <button className="main wide" disabled={busy} onClick={() => takeOver()}><Icon name="person" size={17} /> Take over this chat</button>
        )}
      </footer>
    </aside>
  );
}

function Badge({ state }: { state?: string }) {
  const group = !state ? "not_contacted" : { human_active: "with_team", collecting: "active", confirming: "active", writing: "active" }[state] ?? state;
  return <span className={`status ${group}`}>{GROUPS[group] ?? group}</span>;
}

/** Only what the team must know now. What was saved is shown under the messages. */
function Situation({ data, user }: { data: Shipment; user: string }) {
  const chat = data.conversation;
  const text = chat && {
    needs_human: `${handoff(chat.handoff_reason ?? "")}.`,
    human_active: chat.owner === user ? "You have this chat. The agent is silent." : `${chat.owner} has this chat.`,
    opted_out: "The customer asked for no more messages.",
    closed: `${OUTCOMES[chat.outcome ?? ""] ?? "Closed"}.`,
  }[chat.state];
  return text ? <p className={`situation ${chat.state}`}>{text}</p> : null;
}

const PROBLEMS = ["write_rejected", "write_waiting", "handed_over"];

function Messages({ data, messages, onMore }: {
  data: Shipment; messages: { id: number; sender: string; text: string; at: string }[]; onMore: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => { box.current?.scrollTo({ top: box.current.scrollHeight }); }, [messages.length]);
  const names: Record<string, string> = { customer: "Customer", agent: "Agent", human: "Team" };
  const saved = [
    data.booking === "return" ? "return to the seller confirmed"
      : data.booking && `delivery booked for ${fullDay(data.booking.date)}, ${data.booking.slot}`,
    data.address_corrected && "address corrected",
    data.paid_online && "switched to online payment",
  ].filter(Boolean).join(", ");
  // The messages are right above, so the short list shows only what happened between them.
  const steps = data.timeline.filter((e) => !["message", "write_sent", "phone_viewed"].includes(e.kind)).slice(-5);
  return (
    <div className="messages" role="log" aria-label="Messages" ref={box} tabIndex={0}>
      {messages.length === 0 && <p className="empty">No messages were sent.</p>}
      {messages.map((m) => (
        <div key={m.id} className={m.sender === "customer" ? "line" : "line ours"}>
          {m.sender === "customer" ? <Avatar name={data.customer_name} />
            : <span className={`avatar ${m.sender}`} title={names[m.sender]}><Icon name={m.sender === "agent" ? "bot" : "person"} size={19} /></span>}
          <div className={m.sender === "customer" ? "bubble" : `bubble mine ${m.sender}`} aria-label={names[m.sender]}>
            <p>{m.text}</p>
            <time dateTime={m.at}>{atTime(m.at)}</time>
          </div>
        </div>
      ))}
      {saved && <p className="saved"><Icon name="done" size={22} /><span>TMS updated: {saved}</span></p>}
      {data.tms_pending && <p className="saved waiting"><Icon name="wait" size={22} /><span>A change is still being saved in the TMS</span></p>}
      {steps.length > 0 && (
        <section className="steps" aria-label="Conversation timeline">
          <h3>Conversation timeline</h3>
          <ol>
            {steps.map((e, i) => (
              <li key={i} className={PROBLEMS.includes(e.kind) ? "problem" : undefined}>
                <Icon name={PROBLEMS.includes(e.kind) ? "wait" : "check"} size={12} />
                <span>{e.title}</span> <time dateTime={e.at}>{atTime(e.at)}</time>
              </li>
            ))}
          </ol>
          <button className="link" onClick={onMore}>See every step</button>
        </section>
      )}
    </div>
  );
}

function Details({ data, onReveal }: { data: Shipment; onReveal: () => void }) {
  const [phone, setPhone] = useState("");
  const chat = data.conversation;
  const a = data.address;
  const rows: [string, ReactNode][] = [
    ["Item", data.items.join(", ") || "–"],
    ["Failed", `Attempt ${data.attempt_no}, ${atTime(data.attempted_at)}`],
    ["Courier's remark", data.courier_remark || "–"],
    ["Payment", data.paid_online ? `₹${data.cod_amount}, payment link sent` : `₹${data.cod_amount} in cash`],
    ["Address", <>{[a.line1, a.landmark, a.city, a.pincode].filter(Boolean).join(", ")}{data.address_corrected && <small>Corrected in this case</small>}</>],
    ["Phone", !data.phone_ending ? "Hidden from guests" : phone || (
      <>•••••• {data.phone_ending} <button className="link" onClick={() =>
        api<{ phone: string }>(`/api/shipments/${data.id}/phone`, {}).then((r) => { setPhone(r.phone); onReveal(); }, () => {})
      }>Show</button><small>History records who looked</small></>
    )],
  ];
  if (chat) {
    rows.push(["Language", LANGUAGES[chat.language] ?? chat.language], ["Chat type", SOURCES[chat.source] ?? chat.source]);
    if (chat.customer_link) rows.push(["Customer's view", <a href={chat.customer_link} target="_blank" rel="noreferrer">Open the customer's chat page</a>]);
  }
  return <dl className="details">{rows.map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>;
}

function ReplyBox({ busy, onSend }: { busy: boolean; onSend: (text: string) => Promise<boolean> }) {
  const [text, setText] = useState("");
  async function send(event: FormEvent) {
    event.preventDefault();
    if (text.trim() && (await onSend(text))) setText("");
  }
  return (
    <form className="reply" onSubmit={send}>
      <textarea rows={2} value={text} maxLength={1000} aria-label="Reply to the customer" placeholder="Type a message…"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
      <button className="main send" aria-label="Send" disabled={busy || !text.trim()}><Icon name="send" size={20} /></button>
    </form>
  );
}

function SlotForm({ busy, onSave, onCancel }: { busy: boolean; onSave: (body: object) => void; onCancel: () => void }) {
  const [options, setOptions] = useState<Slots>([]);
  const [day, setDay] = useState("");
  useEffect(() => { api<Slots>("/api/slots").then((s) => { setOptions(s); setDay(s[0]?.date ?? ""); }, () => {}); }, []);
  const slots = options.find((o) => o.date === day)?.slots ?? [];
  return (
    <form className="change" onSubmit={(e) => { e.preventDefault(); onSave({ action: "reattempt", date: day, slot: new FormData(e.currentTarget).get("slot") }); }}>
      <h3>Book a delivery slot</h3>
      <label>Day<select value={day} onChange={(e) => setDay(e.target.value)}>{options.map((o) => <option key={o.date} value={o.date}>{fullDay(o.date)}</option>)}</select></label>
      <label>Time<select name="slot">{slots.map((s) => <option key={s} value={s}>{s.charAt(0).toUpperCase() + s.slice(1)}</option>)}</select></label>
      <FormButtons busy={busy || !day} label="Book slot" onCancel={onCancel} />
    </form>
  );
}

function AddressForm({ address, busy, onSave, onCancel }: {
  address: Record<string, string>; busy: boolean; onSave: (body: object) => void; onCancel: () => void;
}) {
  return (
    <form className="change" onSubmit={(e) => { e.preventDefault(); onSave({ action: "address", ...Object.fromEntries(new FormData(e.currentTarget)) }); }}>
      <h3>Correct the address</h3>
      <label className="full">House and street<input name="line1" defaultValue={address.line1} required minLength={5} maxLength={200} /></label>
      <label>Landmark<input name="landmark" defaultValue={address.landmark} maxLength={100} /></label>
      <label>Pincode<input name="pincode" defaultValue={address.pincode} required pattern="[0-9]{6}" title="6 digits" inputMode="numeric" maxLength={6} /></label>
      <FormButtons busy={busy} label="Save address" onCancel={onCancel} />
    </form>
  );
}

function FormButtons({ busy, label, onCancel }: { busy: boolean; label: string; onCancel: () => void }) {
  return (
    <div className="actions full">
      <button className="main" disabled={busy}>{busy ? "Saving…" : label}</button>
      <button type="button" onClick={onCancel}>Cancel</button>
    </div>
  );
}

import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "./api";
import { Timeline } from "./Timeline";
import { Avatar, Icon, Logo } from "./ui";

type Message = { id: number; sender: "agent" | "customer" | "human"; text: string; at: string };
type Conversation = {
  brand: string; item: string; opted_out: boolean; with_team: boolean; demo: boolean;
  suggestions: string[]; messages: Message[];
};

const time = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" });
const day = new Intl.DateTimeFormat("en-IN", { weekday: "short", day: "numeric", month: "short" });

export function Chat({ token }: { token: string }) {
  const [chat, setChat] = useState<Conversation>();
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState("");
  const [error, setError] = useState("");
  const [showHistory, setShowHistory] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);

  // Reminders and replies from our team can arrive at any time.
  useEffect(() => {
    if (sending) return;
    let current = true;
    const load = () =>
      api<Conversation>(`/api/chat/${token}`).then(
        (c) => { if (current) { setChat(c); document.title = `${c.brand} delivery`; } },
        (e: Error) => current && setError(e.message),
      );
    load();
    const timer = setInterval(load, 4000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [token, sending]);

  const count = chat?.messages.length ?? 0;
  // The braces matter: new browsers return a promise here, and React would call it as a cleanup.
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [count, sending]);

  async function send(text: string) {
    if (!text || sending) return;
    setSending(text);
    setError("");
    try {
      setChat(await api<Conversation>(`/api/chat/${token}/messages`, { text }));
    } catch (e) {
      setDraft(text);
      setError((e as Error).message);
    } finally {
      setSending("");
      input.current?.focus({ preventScroll: true });
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setDraft("");
    send(text);
  }

  if (!chat) {
    return (
      <main className="gate">
        <div className="panel"><Logo /><p role={error ? "alert" : "status"}>{error || "Opening your chat…"}</p></div>
      </main>
    );
  }
  const waits = !sending && !chat.opted_out;

  return (
    <div className={showHistory ? "stage with-history" : "stage"}>
      <div className="chat">
        <header>
          <Avatar name={chat.brand} />
          <div>
            <h1>{chat.brand}</h1>
            <p>{sending ? "typing…" : chat.with_team ? "Our team replies here" : `${chat.item} · with Dellivery`}</p>
          </div>
          {chat.demo && (
            <button className="history-toggle" aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}>
              <Icon name="history" /> <span>What happened</span>
            </button>
          )}
        </header>
        <main role="log" aria-label="Messages">
          {chat.demo && location.search === "?existing" && (
            <p className="day">The transport system could not create a new delivery, so this chat uses an existing one. The name differs from the one you typed.</p>
          )}
          {chat.messages.map((m, i) => {
            const before = chat.messages[i - 1];
            const newDay = !before || dayOf(before.at) !== dayOf(m.at);
            const first = newDay || before.sender !== m.sender;
            return (
              <div key={m.id} className="row">
                {newDay && <p className="day">{dayOf(m.at)}</p>}
                <div className={`bubble${m.sender === "customer" ? " mine" : ""}${first ? " first" : ""}`}>
                  {m.sender === "human" && <strong>Dellivery team</strong>}
                  <p><WithLinks text={m.text} /></p>
                  <span className="meta"><time dateTime={m.at}>{time.format(new Date(m.at))}</time>{m.sender === "customer" && <Ticks />}</span>
                </div>
              </div>
            );
          })}
          {sending && <div className="row"><div className="bubble mine first"><p>{sending}</p></div></div>}
          {sending && !chat.with_team && !chat.opted_out && (
            <div className="row"><div className="bubble first typing" role="status" aria-label={`${chat.brand} is typing`}><i /><i /><i /></div></div>
          )}
          <div ref={end} />
        </main>
        {error && <p className="error" role="alert">{error}</p>}
        {waits && chat.suggestions.length > 0 && !draft && (
          <div className="suggestions" role="group" aria-label="Quick replies">
            {chat.suggestions.map((text) => <button key={text} onClick={() => send(text)}>{text}</button>)}
          </div>
        )}
        <form onSubmit={submit}>
          <input
            ref={input}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={chat.opted_out ? "You have stopped messages from us" : "Type a message"}
            aria-label="Your message"
            maxLength={1000}
            autoComplete="off"
            enterKeyHint="send"
            disabled={chat.opted_out}
            autoFocus
          />
          <button aria-label="Send" disabled={!draft.trim() || !!sending}>
            <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
              <path fill="currentColor" d="M3 20.5v-6.6L12 12 3 10.1V3.5L22 12z" />
            </svg>
          </button>
        </form>
      </div>
      {showHistory && (
        <aside className="history" aria-label="Shipment history">
          <header>
            <h2>What happened</h2>
            <button className="icon-button" aria-label="Close" onClick={() => setShowHistory(false)}><Icon name="close" /></button>
          </header>
          <p>Every step, as the operations team sees it. Only demo chats show this.</p>
          <Timeline url={`/api/demo/timeline/${token}`} refresh={chat} />
        </aside>
      )}
    </div>
  );
}

function dayOf(iso: string) {
  const date = new Date(iso);
  return date.toDateString() === new Date().toDateString() ? "Today" : day.format(date);
}

function Ticks() {
  return (
    <svg viewBox="0 0 18 12" width="17" height="11" role="img" aria-label="Received" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round">
      <path d="M1 6.5 4.5 10 11 2.5M7.5 9l1 1L15 2.5" />
    </svg>
  );
}

function WithLinks({ text }: { text: string }) {
  return text.split(/(https:\/\/\S+)/).map((part, i) =>
    part.startsWith("https://") ? <a key={i} href={part} target="_blank" rel="noreferrer">{part}</a> : part,
  );
}

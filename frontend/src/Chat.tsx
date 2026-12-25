import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "./api";
import { Timeline } from "./Timeline";

type Message = { id: number; sender: "agent" | "customer" | "human"; text: string; at: string };
type Conversation = { brand: string; item: string; opted_out: boolean; demo: boolean; messages: Message[] };

const time = new Intl.DateTimeFormat("en-IN", { hour: "numeric", minute: "2-digit" });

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
        (c) => current && setChat(c),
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
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [count, sending]);

  async function send(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setDraft("");
    setSending(text);
    setError("");
    try {
      setChat(await api<Conversation>(`/api/chat/${token}/messages`, { text }));
    } catch (e) {
      setDraft(text);
      setError((e as Error).message);
    } finally {
      setSending("");
      input.current?.focus();
    }
  }

  if (!chat) return <main className="start"><p role="status">{error || "Opening your chat…"}</p></main>;

  return (
    <div className={showHistory ? "with-history" : undefined}>
    <div className="chat">
      <header>
        <span className="avatar" aria-hidden="true">D</span>
        <div>
          <h1>Dellivery</h1>
          <p>{chat.brand} · {chat.item}</p>
        </div>
        {chat.demo && (
          <button className="history-toggle" aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}>
            What happened
          </button>
        )}
      </header>
      <main role="log" aria-label="Messages">
        {chat.messages.map((m) => (
          <div key={m.id} className={m.sender === "customer" ? "bubble mine" : "bubble"}>
            {m.sender === "human" && <strong>Dellivery team</strong>}
            <p><WithLinks text={m.text} /></p>
            <time dateTime={m.at}>{time.format(new Date(m.at))}</time>
          </div>
        ))}
        {sending && <div className="bubble mine"><p>{sending}</p></div>}
        {sending && <div className="bubble typing" role="status" aria-label="Dellivery is typing"><i /><i /><i /></div>}
        <div ref={end} />
      </main>
      {error && <p className="error" role="alert">{error}</p>}
      <form onSubmit={send}>
        <input
          ref={input}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          placeholder={chat.opted_out ? "You have stopped messages from us" : "Type a message"}
          aria-label="Your message"
          maxLength={1000}
          autoComplete="off"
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
          <button onClick={() => setShowHistory(false)}>Close</button>
        </header>
        <p>Every step, as the operations team will see it. Only demo chats show this.</p>
        <Timeline url={`/api/demo/timeline/${token}`} refresh={chat} />
      </aside>
    )}
    </div>
  );
}

function WithLinks({ text }: { text: string }) {
  return text.split(/(https:\/\/\S+)/).map((part, i) =>
    part.startsWith("https://") ? <a key={i} href={part} target="_blank" rel="noreferrer">{part}</a> : part,
  );
}

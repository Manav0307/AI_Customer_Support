# Architecture

## Overview
```text
TMS (webhook, polling as backup)
        |
        v
   Ingestion ----> Postgres <---- Worker (retries, reminders, recovery)
                      ^               |
                      |               v
Customer chat --> Orchestrator --> TMS gateway --> TMS
Eval API ------->     |
Ops console ----->    +--> Rules --> masking --> free AI (unclear text only)
                      +--> Policy checks --> templates --> send gate
```

One FastAPI service runs the API, the worker and the built React pages. Postgres is the only store. This suits Render's free plan, which has no background workers.

## Technology
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy with Alembic, and httpx.
- **Frontend:** React, TypeScript and Vite. Live updates use server-sent events.
- **Database:** Postgres. Due reminders and retries are columns there, so Redis is not needed.
- **AI:** Qwen 3.8 27B on Groq, then GPT-OSS 120B on Groq, then Gemini 3.5 Flash-Lite. All free. The comparison is in [ai-models.md](docs/ai-models.md).
- **Tests:** pytest with a real Postgres database and the fake TMS. Screens were checked by hand in a browser.

## Why we need our own database
The TMS stores shipments and delivery updates. It does not store our chats, confirmations, retries, reminders, takeovers, AI cost or metrics.

## Components
- **Ingestion:** saves each NDR once. Webhooks bring new ones in at once; polling finds what the webhook drops.
- **Orchestrator:** owns conversation state and handles one message at a time per chat.
- **Understanding:** rules for STOP, yes/no, dates, slots and pincodes, then AI for masked text that the rules understand only partly or not at all.
- **Policy:** checks dates, serviceability, brand permissions and opt-outs. Only this code approves a write.
- **TMS gateway:** the only route to the TMS, with one limiter per key. At most 29 calls in any 60 seconds, of which polling may use 20.
- **Send gate:** the only route to customers. It checks opt-out and forbidden promises. Details are in [safety.md](docs/safety.md).
- **Worker:** finds due work in Postgres, retries writes, sends reminders and recovers after a crash.

## How a failed delivery reaches us
1. At startup the app gives the TMS its secret webhook address, once per address, and retries until it is accepted.
2. Each event is saved in `webhook_events` before we answer, so a restart loses nothing. We keep the shipment number, not customer details.
3. The worker wakes at once and reads the real shipment from the TMS. The event itself is only a signal, so a forged one cannot invent or change anything.
4. Repeats join the event that is still waiting. More than three events together cost one poll instead of one call each, which keeps a burst within the rate limit.
5. If the TMS fails, the event is retried for several minutes.
6. An event without a shipment number leads to an immediate poll. We log only its field names.

**Backup:** the TMS engineer told us the webhook drops events. We read the newest page every 5 minutes (every minute without a webhook) and everything once an hour. New NDRs appear on the last page, so a normal poll reads one or two.

**Outreach** contacts only deliveries that failed after we connected and in the last 24 hours. The desk may already be working on older ones.

The timeline shows "Received by webhook" or "Found by polling". Analytics shows the last webhook and how many only polling found.

## Conversation states
```text
collecting -> confirming -> writing -> resolved
```
- `collecting` repeats until the details are complete and valid.
- `confirming` returns to `collecting` if the customer changes something.
- `writing` stays pending during a TMS outage; it never claims success.
- Any state can move to `needs_human`, `human_active`, `closed` or `opted_out`.

## Message flow
1. Save the customer's message and lock that conversation.
2. Check for STOP, then human takeover.
3. Extract dates, slots and address details on our server.
4. If something is still unclear and the message cannot contain an address, send masked text to AI and validate its JSON.
5. Apply policy and create a numbered proposal.
6. On a clear yes to that proposal, save the write intent.
7. Send the TMS write, verify if uncertain, then tell the customer.
8. Record each step in the timeline and update the console.

## Safe write flow
1. In one database transaction, save the action, its data and a fixed Idempotency-Key.
2. Read the shipment. If the desk or courier has already closed it, stop and pass the chat to a person. If it already has this exact change, finish without sending.
3. Send the request through the limiter.
4. **Success:** check that the response is for this shipment, then store the result.
5. **Timeout, 429 or 5xx:** retry with the same key.
6. **Result still unknown:** read the shipment and compare it with the intent. If that fails too, the worker tries again later.
7. **Invalid request:** stop and ask for a correction or a human.
8. **Restart:** load unfinished writes and continue from step 2.

A change made by someone else between steps 2 and 3 can still be overwritten, because the TMS has no conditional write. That gap is normally under a second, or up to a minute when the rate limit is used up. When one yes covers two changes, only the first reads the shipment.

A unique database rule allows one active re-attempt per NDR. A lost response therefore cannot create a second one.

## Shipment timeline
- Each step adds one row to `events`, in the same transaction as the change it describes.
- The database refuses updates and deletes on that table.
- Events point to messages, proposals and writes, so private text is stored in one place.
- It answers "why was this booked?": the customer's words, what we understood and who read it (rules or which AI model), our exact proposal, their yes, the request sent, every failed try, and the TMS result.
- Demo chats show it under "What happened". The operations console shows it for every shipment, behind a login.

## Human takeover
- Taking over waits for any reply in progress, cancels an open proposal and silences the agent. One person owns a chat; someone else can take it only after a warning.
- Changes made by the desk use the same checks, saved intent, fixed key and retries as the agent's.
- **Changing a booked slot** needs a second click, because the TMS records another booking. We first check that the TMS still shows our own booking. If it doesn't, we stop. The old write is marked `replaced`; if the TMS refuses the new one, the old one stays valid.
- Handing back continues with the agent's next question, or closes the chat if a slot or return is already saved.

## Reply buttons
- The customer chat offers likely answers as buttons, such as "Yes" or "Monday evening". They come from `app/agent/suggestions.py`.
- A tap sends plain text, so buttons and typing follow the same path and the same checks.
- Every button text works without AI, in all four languages, and offers only slots that can be booked. Tests check this.
- Addresses have no buttons, because the customer must type them.

## Brand settings
- Each brand has a tone (neutral, friendly or formal), the languages the agent writes, and the actions it may take.
- Settings only narrow the agent. STOP, privacy, the ban on promises and the clear yes are not settings.
- An action that is not allowed goes to a person. If online payment is off, the agent says so and offers a slot instead.
- The limit is checked before we ask and again after the yes, in case it changed in between.
- The agent still understands every language, and replies in the closest one the brand allows.
- Settings belong to one TMS account, so test accounts always use the defaults.

## AI contract
- **Input:** the masked latest message and our last question.
- **Output:** intent, day, slot and language. Nothing else is accepted.
- **Order:** rules, three models in turn, a clarifying question (twice), then a human.
- AI never receives keys or private data, calls the TMS, or writes customer replies.

## Database
- `tenants`: TMS connection with encrypted key
- `brand_settings`: tone, allowed actions and languages; no row means the defaults
- `ndrs`: failed deliveries loaded from the TMS, and how we heard about each
- `webhook_events`: signals from the TMS and whether we have processed them
- `conversations`, `messages`: state, language, owner and chat history
- `proposals`: exactly what the customer was asked to confirm
- `tms_writes`: intent, unique key, attempts and result
- `events`: append-only shipment timeline
- `opt_outs`: hashed phone per tenant
- `ai_calls`: model, tokens and time, without message text

## Main API
- `POST /api/eval/conversations`: takes `awb` and `tms_api_key`; returns `conversation_id` and `messages`
- `POST /api/eval/conversations/{id}/messages`: takes `text`; returns `messages` after any TMS write
- `POST /api/webhooks/tms/{token}`: receives failed-delivery signals; the secret token keeps strangers out
- `GET /api/chat/{token}`, `POST /api/chat/{token}/messages`: customer web chat, through a signed link
- `POST /api/demo/conversations`: creates a sandbox NDR and opens its chat, or uses an existing one if the TMS cannot create it; only when `DEMO_ENABLED=true`
- `GET /api/shipments`, `GET /api/shipments/{id}`, `GET /api/metrics`: console list, one case with its chat and timeline, and the numbers
- `POST /api/conversations/{id}/takeover`, `/messages`, `/changes`, `/handback`, `/finish`: human actions
- `POST /api/shipments/{id}/contact`, `/phone`: start a chat by hand, show a phone number
- `GET /api/connection`: how failures reached us in the last 24 hours
- `POST /api/login`, `POST /api/guest`, `POST /api/logout`, `GET /api/me`: console login; guests get a limited view, described in [safety.md](docs/safety.md)
- `GET /api/brands`, `POST /api/brands`: brand settings
- `GET /api/stream`: tells open consoles that something changed, so they reload
- `GET /api/demo/timeline/{token}`: a demo chat's timeline; never for real customers
- `GET /health`: service check

The eval endpoints follow the brief exactly and work only when `EVAL_HOOKS_ENABLED=true`. Supplied keys are encrypted and never logged. Starting the same open shipment again returns its existing conversation.

## Console layout
- **Ops Console:** five key numbers, the live list with filters, two trends, and one open shipment on the right.
- **Analytics:** results by day and by reason, and the cost per rescue. **Settings:** tone, languages and actions per brand.
- The trend shows the period's average, not a target, because the discovery note sets no rescue target before week 1.
- The divider between the list and the open shipment can be dragged, or moved with the arrow keys. The browser remembers the width.
- On tablets and phones, the open shipment covers the page and the menu shrinks or moves to the bottom.

## Metrics
Every number covers deliveries that **failed** in the chosen period, so the numbers can be compared with each other.
- **Contacted:** shipments to which we sent at least one message.
- **Pending:** contacted shipments with nothing saved yet, except closed chats and opt-outs.
- **Resolved:** contacted shipments with an outcome saved in the TMS, including RTO.
- **Rescued %:** shipments with a re-attempt, address fix or prepaid switch saved in the TMS and no return, divided by contacted.
- **Time to resolve:** median time from the failed attempt to the saved outcome.
- **Cost per rescue:** messages and AI for all chats, successful or not, at paid prices, divided by rescued shipments. Hosting and desk time are shown separately. Prices are in `app/costs.py`; the reasoning is in [evaluation.md](docs/evaluation.md).

## Trade-offs
Each choice below has a cost, which we accepted for a five-day pilot.

| We chose | Instead of | Why | What it costs us |
|---|---|---|---|
| Rules first, AI only for unclear messages | AI for every message | Predictable, fast, nearly free, and less private data leaves our server | New wording needs new rules or falls back to AI; about 86% correct on unseen messages |
| Approved wording for replies | Text written by AI | The agent cannot invent a promise or a wrong date | Replies sound less personal, and each language needs its own wording |
| A clear yes before every TMS change | Acting at once | A misread message cannot book a wrong slot | One more message per chat |
| Webhook, with polling as backup | Only one of them | Fast contact, and nothing is lost when the TMS drops an event | More code, and some of the rate limit goes to polling |
| Read the shipment before each write | Trusting our own copy | We do not overwrite what the desk or courier did | One more TMS call, and a gap of under a second remains |
| A person handles changes to a booked slot | The agent rebooks | The TMS records every rebooking as a second booking | More work for the team |
| Postgres for data, retries and reminders | Redis or a queue service | One thing to run, and a change and its event are saved together | Not built for very high volume |
| One service with one process | Separate web and worker services | Free hosting has no workers, and locks stay simple | To grow beyond one process, chat locks must move to the database |
| Web chat | Real WhatsApp | Business approval takes longer than the pilot | Reach and reply rates on WhatsApp are still unproven |
| Guests may enter the demo console | Password only | Anyone can review it at once | Private details must be removed on the server, and this must be off in a real launch |
| Free AI and hosting plans | Paid plans | No cost for a pilot | Daily AI limits and no service guarantee |

## Still to confirm
- How often the TMS drops webhooks. Analytics counts what only polling found.
- Slot hours. We assume morning starts at 9, afternoon at 12 and evening at 17.

TMS behaviour measured in Phase 0 is in [tms-notes.md](docs/tms-notes.md).

# Architecture

## Overview
```text
TMS (poll / webhook)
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
- **Database:** Postgres. It also holds the job queue, so Redis is not needed.
- **AI:** a small provider interface. The provider is not chosen yet; it is set in configuration.
- **Tests:** pytest, the fake TMS and Playwright for main console flows.

## Why we need our own database
The TMS stores shipments and delivery updates. It does not store our chats, confirmations, retries, reminders, takeovers, AI cost or metrics.

## Components
- **Ingestion:** saves each NDR once from polling or webhooks. New NDRs appear on the last page, so a normal poll reads one or two pages, with a full load every hour.
- **Orchestrator:** owns conversation state and handles one message at a time per chat.
- **Understanding:** rules for STOP, yes/no, dates, slots and pincodes, then AI for unclear masked text.
- **Policy:** checks dates, serviceability, brand permissions and opt-outs. Only this code approves a write.
- **TMS gateway:** the only route to the TMS, with one limiter per key. At most 29 calls in any 60 seconds, of which polling may use 20.
- **Send gate:** the only route to customers. It checks opt-out, takeover and forbidden promises.
- **Worker:** takes jobs from Postgres, retries writes, sends reminders and recovers after a crash.

## Conversation states
```text
OPEN -> COLLECTING -> AWAITING_CONFIRMATION -> WRITING -> RESOLVED
```
- `COLLECTING` repeats until the details are complete and valid.
- `AWAITING_CONFIRMATION` returns to `COLLECTING` if the customer changes something.
- `WRITING` stays pending during a TMS outage; it never claims success.
- Any state can move to `NEEDS_HUMAN`, `HUMAN_ACTIVE`, `CLOSED_POLITELY` or `OPTED_OUT`.

## Message flow
1. Save the customer's message and lock that conversation.
2. Check for STOP, then human takeover.
3. Extract dates, slots and address details on our server.
4. If still unclear and safe, send masked text to AI and validate its JSON.
5. Apply policy and create a numbered proposal.
6. On a clear yes to that proposal, save the write intent.
7. Send the TMS write, verify if uncertain, then tell the customer.
8. Record each step in the timeline and update the console.

## Safe write flow
1. In one database transaction, save the action, its data and a fixed Idempotency-Key.
2. Send the request through the limiter.
3. **Success:** check that the response is for this shipment, then store the result.
4. **Timeout, 429 or 5xx:** retry with the same key.
5. **Result still unknown:** read the shipment and compare it with the intent. If that fails too, the worker tries again later.
6. **Invalid request:** stop and ask for a correction or a human.
7. **Restart:** load unfinished writes and continue from step 4.

A unique database rule allows one active re-attempt per NDR. A lost response therefore cannot create a second one.

## AI contract
- **Input:** masked latest message, failure reason, current question and language.
- **Output:** intent, day, slot, language and confidence. Nothing else is accepted.
- **Order:** rules, main model, backup model, clarifying question, human.
- AI never receives keys or private data, calls the TMS, or writes customer replies.

## Database
- `tenants`: TMS connection with encrypted key
- `brands`: tone, allowed actions and languages
- `ndrs`: failed deliveries loaded from the TMS
- `conversations`, `messages`: state, language, owner and chat history
- `proposals`: exactly what the customer was asked to confirm
- `tms_writes`: intent, unique key, attempts and result
- `events`: append-only shipment timeline
- `opt_outs`: hashed phone per tenant
- `jobs`: reminders, retries and polling
- `llm_usage`: model, tokens, time and cost
- `users`: console login and role

## Main API
- `POST /api/eval/conversations`: takes `awb` and `tms_api_key`; returns `conversation_id` and `messages`
- `POST /api/eval/conversations/{id}/messages`: takes `text`; returns `messages` after any TMS write
- `POST /api/webhooks/tms/{token}`: receives NDR signals; the secret token keeps strangers out
- `GET /api/conversations`, `GET /api/shipments/{awb}/timeline`, `GET /api/metrics`: console data
- `POST /api/conversations/{id}/takeover`, `/handback`, `/messages`: human actions
- `GET /api/stream`: live console updates
- `GET /health`: service check

The eval endpoints follow the brief exactly and work only when `EVAL_HOOKS_ENABLED=true`. Supplied keys are encrypted and never logged. Starting the same open shipment again returns its existing conversation.

## Metrics
- **Contacted:** shipments whose first message was delivered.
- **Resolved:** shipments with a final saved outcome, including RTO.
- **Rescued %:** shipments with a re-attempt, address fix or prepaid switch saved in the TMS, divided by contacted.
- **Time to resolve:** median time from the failed attempt to the saved outcome.
- **Cost per rescue:** total cost, including unsuccessful chats, divided by rescued shipments.

## Still to confirm
- The webhook format, after the first deployment.
- The actual AI limits, once the provider is chosen.

TMS behaviour measured in Phase 0 is in [tms-notes.md](tms-notes.md).

# Dellivery NDR rescue agent

An AI agent that contacts customers after a failed delivery, fixes the problem in their language and updates the transport system (TMS).

**Live:** https://ai-customer-support-nwya.onrender.com

## Try it in 3 minutes
No account or password is needed.

1. **Be the customer.** Open the [live app](https://ai-customer-support-nwya.onrender.com), choose why the delivery failed and click **Start chat**. Reply in English, Hindi, Hinglish or Tamil, for example "kal shaam ko bhej do", then "haan". Click **What happened** to see every step, including the write to the TMS.
2. **Be the operations team.** Open the [console](https://ai-customer-support-nwya.onrender.com/console) in a second tab and click **Explore as guest**. Your chat is at the top of the list.
3. **Take over.** In the customer's tab, write "I want to talk to a person". In the console, open the chat, click **Take over this chat** and reply. Your answer appears in the customer's tab within seconds. Then book a slot or hand the chat back.
4. **Look around.** Analytics shows rescues, cost per rescue and how failures reach us. Settings shows what each brand allows.

Guests can work on demo chats only. Names, addresses and phone numbers of other customers are hidden, and the team's own login has full access. The automated test endpoints are [described below](#test-endpoints).

## Test logins
| Where | How to enter | What you can do |
|---|---|---|
| Customer chat | No login. Click **Start chat** on the home page | Write as the customer |
| Console, as a guest | No login. Click **Explore as guest** | See everything with private details hidden, and work on demo chats |
| Console, as the team, on your own computer | Any name, password `local-console` | Everything |
| Console, as the team, live | Private password, not published | Everything |
| Test endpoints | Your own TMS sandbox key, sent in the request | Play a conversation automatically |

## Feature status
| Requirement | Status | Where to look |
|---|---|---|
| M1 Discovery note | Done | [docs/discovery.md](docs/discovery.md) |
| M2 TMS integration: retries, rate limit, pages, safe writes | Done | `backend/app/tms/`, [TMS notes](docs/tms-notes.md) |
| M3 Conversation agent in English, Hindi, Hinglish and Tamil | Done | Home page, `backend/app/agent/` |
| M4 Write-back and timeline | Done | "What happened" in a demo chat |
| M5 Ops console: live list, filters, takeover, metrics | Done | [/console](https://ai-customer-support-nwya.onrender.com/console) |
| M6 Safety: masking, no promises, STOP | Done | [docs/safety.md](docs/safety.md) |
| G1 Evaluation and ₹ cost per rescue | Done | [docs/evaluation.md](docs/evaluation.md), Analytics |
| G2 Settings per brand | Done | Settings in the console |
| Bonus: pincode check | Done, live | Choose "Address problem" in a demo chat |
| Bonus: replies in Hindi and Tamil script | Done, live | Choose the language in a demo chat |
| Bonus: outbound voice call | **Not built** | – |

**Known limits**
- The customer channel is our own web chat, not real WhatsApp.
- The Hindi and Tamil wording has not been checked by native speakers yet.
- Expect about 86% correct conversations on wording the agent has never seen.
- Free AI plans allow a few hundred unclear messages a day. After that, those chats go to a person.

**More documents:** [architecture and trade-offs](ARCHITECTURE.md), [plan](docs/PLAN.md), [AI model choice](docs/ai-models.md), [how to go live](docs/deploy.md).

## Setup
You need Docker. No keys are needed, because this uses our fake TMS. To add AI, copy `.env.example` to `.env` and fill in `GROQ_API_KEY` or `GEMINI_API_KEY`. The other values are explained there and in [how to go live](docs/deploy.md).

```
docker compose up --build
```

- App: http://localhost:8010. Start a demo chat there and reply as the customer. "What happened" shows every step behind it.
- Operations console: http://localhost:8010/console. Enter as a guest, or as the team: the local password is `local-console`, unless you set `CONSOLE_PASSWORD` in `.env`.
- Fake TMS: http://localhost:9010 (returns a random 500 on about 5% of calls)

The app loads 2,000 failed deliveries in the background. It takes about 2 minutes, because it respects the TMS rate limit.

To see the webhook work, make a delivery fail and watch it appear in the console within a second. The fake TMS drops 10% of its webhooks, like the real one might; polling finds those within 5 minutes.

```
curl -X POST localhost:9010/v1/sandbox/ndr -H "Authorization: Bearer tms_dev" -H "Content-Type: application/json" -d '{"reason_code": "COD_NOT_READY", "language": "hi", "customer_name": "Priya"}'
```

Without an AI key, the agent still works, but passes unclear messages to a person.

## Test endpoints
With `EVAL_HOOKS_ENABLED=true`:

```
curl -X POST localhost:8010/api/eval/conversations -H "Content-Type: application/json" -d '{"awb": "...", "tms_api_key": "tms_dev"}'
curl -X POST localhost:8010/api/eval/conversations/ID/messages -H "Content-Type: application/json" -d '{"text": "tomorrow evening"}'
```

## Develop
You need Python 3.13 and Node 22.

```
python -m venv .venv
.venv/Scripts/activate          # Windows; use source .venv/bin/activate elsewhere
pip install -e "backend[dev]"
docker compose up -d db          # the tests need Postgres
cd backend
pytest
ruff check .
```

To play all evaluation conversations and rewrite `evals/report.md`, run `python evals/run.py` from the main folder.

For the frontend, run `npm install` and `npm run dev` in `frontend/`. It expects the app on port 8010.

## Check the fake TMS against the real sandbox
Copy `.env.example` to `.env`, add your sandbox key, then run this from `backend/`:

```
TMS_LIVE=1 pytest tests/test_tms_contract.py
```

In PowerShell, run `$env:TMS_LIVE=1` first, then `pytest tests/test_tms_contract.py`. It takes about a minute because of the sandbox's rate limit.

## AI usage log
**Building the project.** We used Claude Code, Anthropic's coding assistant, from 24 to 27 December 2026.

| Work | What AI did | What the developer did |
|---|---|---|
| Planning and discovery | Read the brief and the call transcript, and drafted the plan and the discovery note | Set the goals and approved each phase |
| Code | Wrote the backend, frontend, fake TMS and deployment files | Chose FastAPI, free AI models, Render and Supabase; chose webhooks first with polling as backup; set the console layout; made every commit |
| Tests and evaluation | Wrote and ran the tests, and wrote the harder test conversations | Tried the app and reported problems |
| Hindi, Hinglish and Tamil wording | Wrote it | Review by native speakers is still open |
| Documents | Wrote them | Asked for changes |
| Going live | Prepared the settings and tested the live app | Created the accounts, entered the keys and deployed |

**Inside the product.** AI reads only messages our rules cannot fully understand, after private details are masked. It fills in a small form and never writes to customers or to the TMS.

| Order | Model | Provider |
|---|---|---|
| 1 | Qwen 3.8 27B | Groq |
| 2 | GPT-OSS 120B | Groq |
| 3 | Gemini 3.5 Flash-Lite | Google |

How we compared them is in [docs/ai-models.md](docs/ai-models.md). In our evaluation, the 300 sample conversations needed no AI calls and our 100 harder ones needed 35.

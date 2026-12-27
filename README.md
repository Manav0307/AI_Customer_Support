# Dellivery NDR rescue agent

An AI agent that contacts customers after a failed delivery, fixes the problem in their language and updates the transport system (TMS).

**Live:** https://ai-customer-support-nwya.onrender.com. Start a demo chat there and reply as the customer.

**Status:** complete and live: setup, [discovery note](docs/discovery.md), TMS integration, the conversation agent, write-back with a timeline per shipment, [safety](docs/safety.md), the operations console, brand settings, and an [evaluation with the cost per rescue](docs/evaluation.md). See the [plan](docs/PLAN.md), [architecture](docs/ARCHITECTURE.md), [AI model choice](docs/ai-models.md) [TMS notes](docs/tms-notes.md) and [how to go live](docs/deploy.md).

## Run it
You need Docker.

```
docker compose up --build
```

- App: http://localhost:8010. Start a demo chat there and reply as the customer. "What happened" shows every step behind it.
- Operations console: http://localhost:8010/console. The local password is `local-console`, unless you set `CONSOLE_PASSWORD` in `.env`.
- Fake TMS: http://localhost:9010 (returns a random 500 on about 5% of calls)

The app loads 2,000 failed deliveries in the background. It takes about 2 minutes, because it respects the TMS rate limit.

To see the webhook work, make a delivery fail and watch it appear in the console within a second. The fake TMS drops 10% of its webhooks, like the real one might; polling finds those within 5 minutes.

```
curl -X POST localhost:9010/v1/sandbox/ndr -H "Authorization: Bearer tms_dev" -H "Content-Type: application/json" -d '{"reason_code": "COD_NOT_READY", "language": "hi", "customer_name": "Priya"}'
```

This uses the fake TMS, so it needs no keys. Without `GROQ_API_KEY` or `GEMINI_API_KEY` in `.env`, the agent still works, but passes unclear messages to a person.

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

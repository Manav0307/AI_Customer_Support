# Dellivery NDR rescue agent

An AI agent that contacts customers after a failed delivery, fixes the problem in their language and updates the transport system (TMS).

**Status:** Phases 0 to 2 complete: setup, [discovery note](docs/discovery.md) and TMS integration. See the [plan](docs/PLAN.md), [architecture](docs/ARCHITECTURE.md) and [TMS notes](docs/tms-notes.md).

## Run it
You need Docker.

```
docker compose up --build
```

- App: http://localhost:8010
- Fake TMS: http://localhost:9010 (returns a random 500 on about 5% of calls)

The app loads 2,000 failed deliveries in the background. It takes about 2 minutes, because it respects the TMS rate limit.

This uses the fake TMS, so it needs no keys.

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

For the frontend, run `npm install` and `npm run dev` in `frontend/`. It expects the app on port 8010.

## Check the fake TMS against the real sandbox
Copy `.env.example` to `.env`, add your sandbox key, then run this from `backend/`:

```
TMS_LIVE=1 pytest tests/test_tms_contract.py
```

In PowerShell, run `$env:TMS_LIVE=1` first, then `pytest tests/test_tms_contract.py`. It takes about a minute because of the sandbox's rate limit.

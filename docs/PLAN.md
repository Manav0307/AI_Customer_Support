# Dellivery NDR rescue agent: project plan

The technical design is in [ARCHITECTURE.md](ARCHITECTURE.md). Detailed working notes for each phase are kept outside this repository.

## Phases
0. Setup and TMS probing ([findings](tms-notes.md))
1. [Discovery note](discovery.md) (M1)
2. TMS client and ingestion (M2)
3. Conversation agent and test hooks (M3)
4. Write-back and timeline (M4)
5. Safety and privacy (M6)
6. Ops console (M5)
7. Evaluation, cost and brand settings (G1, G2)
8. Deployment, bonus and walkthrough

Masking, the opt-out gate and a first Render deployment start early. Phases 5 and 8 complete and test them.

## Decisions made
- **Backend:** Python with FastAPI. **Console and customer chat:** React, served by FastAPI. **Database:** Postgres.
- **AI:** free models only, behind one interface so we can switch models by changing configuration.
- **Hosting:** Render.
- **Submission:** 27 December 2026. It does not decide scope or quality; the "done when" checks do.

## What "free" means for this project
- **AI quota:** Groq allows 100 requests a day per model (measured), and we use three models. See [ai-models.md](ai-models.md). Our server therefore handles clear messages with rules and calls AI only for unclear ones.
- **Sleep:** a free Render service sleeps after 15 idle minutes and takes about a minute to wake. That can fail an automated test, so we need a keep-alive check.
- **Database:** free Render Postgres expires 30 days after creation, has no backups, and is deleted 14 days later.
- **Conclusion:** free is suitable for the pilot demo. A real launch across 2,000 brands needs paid hosting and AI quota. The code will not need to change, only configuration.

## What I need from you
- **Before Phase 0:** permission to start, and a new public GitHub repository created after the brief unlocked.
- **Before Phase 3:** your choice of AI provider and its free API key. Groq is my current suggestion; see Phase 3.
- **Before the first deployment:** a Render account connected to that repository.
- **During Phase 3:** a Hindi speaker and a Tamil speaker to check the message wording.
- **Phase 8:** your choice on voice, and time to rehearse the walkthrough.

Put keys in the local `.env` file or Render settings. Never paste them into chat or commit them.

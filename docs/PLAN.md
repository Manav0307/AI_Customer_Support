# Dellivery NDR rescue agent: project plan

Each phase has its own file with the work, challenges and solutions, what I need from you, and how we know it is finished. The technical design is in [ARCHITECTURE.md](ARCHITECTURE.md).

## Phases
0. [Setup and TMS probing](phases/phase-0-setup-and-tms-probing.md)
1. [Discovery note](phases/phase-1-discovery.md) (M1)
2. [TMS client and ingestion](phases/phase-2-tms-integration.md) (M2)
3. [Conversation agent and test hooks](phases/phase-3-conversation-agent.md) (M3)
4. [Write-back and timeline](phases/phase-4-write-back-and-timeline.md) (M4)
5. [Safety and privacy](phases/phase-5-safety.md) (M6)
6. [Ops console](phases/phase-6-ops-console.md) (M5)
7. [Evaluation, cost and brand settings](phases/phase-7-evaluation-cost-brands.md) (G1, G2)
8. [Deployment, bonus and walkthrough](phases/phase-8-deploy-bonus-walkthrough.md)

Masking, the opt-out gate and a first Render deployment start early. Phases 5 and 8 complete and test them.

## Decisions made
- **Backend:** Python with FastAPI. **Console and customer chat:** React, served by FastAPI. **Database:** Postgres.
- **AI:** free models only, behind one interface so we can switch models by changing configuration.
- **Hosting:** Render.
- **Submission:** 27 December 2026. It does not decide scope or quality; the "done when" checks do.

## What "free" means for this project
- **AI quota:** Groq's published table shows 100 requests a day per model. Our server therefore handles clear messages with rules and calls AI only for unclear ones.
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

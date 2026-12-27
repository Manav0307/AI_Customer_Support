# Going live

One Docker service on Render, one Postgres database on Supabase, and a free monitor that keeps both awake.

## Render settings
Create a **Web Service** from the GitHub repo: language Docker, branch `main`, region Singapore, instance Free. Set the health check path to `/health`.

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | The Supabase **Session pooler** address, port 5432 |
| `APP_SECRET` | 32 characters or more. Never change it: saved TMS keys, chat links and the webhook address depend on it |
| `CONSOLE_PASSWORD` | 12 characters or more |
| `TMS_BASE_URL`, `TMS_API_KEY` | From the TMS |
| `GROQ_API_KEY`, `GEMINI_API_KEY` | From the AI providers |
| `EVAL_HOOKS_ENABLED` | `true` for automated tests |
| `DEMO_ENABLED` | `true` for a sandbox TMS only: anyone can then change its shipments and enter the console as a guest |
| `OUTREACH_ENABLED` | `true` to contact customers automatically |

`PUBLIC_URL` is needed only if the host does not provide `RENDER_EXTERNAL_URL`. Without either, the app cannot register its webhook and polls every minute.

## What happens at the first start
1. The app creates its tables.
2. It registers its webhook address with the TMS, and tries again if that fails.
3. It loads all open failed deliveries, which takes about 2 minutes. Nobody is contacted about these; outreach is only for deliveries that fail after this moment.

## Keep it awake
A free Render service sleeps after 15 minutes without visitors, and could then miss webhooks. Set an uptime monitor to open `/health` every 10 minutes. It also queries the database, so Supabase stays active.

## Database
- **Region:** choose the one closest to the app. A confirmed booking needs about 57 trips to the database, so distance is felt quickly.
- **Connections:** Supabase allows 15 on its free plan. The app uses at most 10; change this with `DATABASE_CONNECTIONS`.
- **Safety:** connections are encrypted, and every table is locked, so Supabase's public data API cannot read them.
- **Backup:** with the address in a variable `U`, run this, and restore the file with `pg_restore --no-owner`:

```
docker run --rm -e U postgres:17-alpine sh -c 'pg_dump "$U?sslmode=require" --schema=public --no-owner --no-privileges -Fc' > backup.dump
```

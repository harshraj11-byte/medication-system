# Deploying ElderMed

Drop these files over your existing project (they replace `app.py`, `config.py`,
`extensions.py`, `requirements.txt`, `seed.py`; the rest are new). Rename `_gitignore` to
`.gitignore` if you haven't already.

## 1. Test locally in Docker

```bash
cp .env.example .env
# edit .env: set SECRET_KEY and ADMIN_PASSWORD (12+ chars)
# for plain http://localhost also add: SESSION_COOKIE_SECURE=false
docker compose up --build
```
Open http://127.0.0.1:8000 and sign in with `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
`/health` should return `{"status":"ok"}`.

## 2. Deploy on a VPS with automatic HTTPS

1. Point a domain's DNS A record at the server.
2. In `.env` set `DOMAIN`, `SECRET_KEY`, `ADMIN_PASSWORD`, and `WEB_BIND=127.0.0.1`.
3. `docker compose --profile https up -d --build`

Caddy fetches the certificate. HTTPS is also required for the camera QR scanner.

## 3. Deploy on a PaaS (Render, Railway, Fly.io...)

Use the Dockerfile. Set the same environment variables, and either:
- attach a **persistent disk/volume mounted at `/data`** (SQLite), single instance only; or
- set `DATABASE_URL` to a managed PostgreSQL and add `psycopg2-binary` to requirements.txt.

Without one of these, the database is lost on every redeploy.

## What changed

- `SECRET_KEY` is mandatory in production (app refuses to start otherwise).
- Production never seeds demo data. First start creates one admin from `ADMIN_*` variables
  (or run `flask --app app create-admin`).
- `seed_database()` now refuses to run unless `DEMO_MODE=true`, so the CLI and the
  Settings > Reset button can't wipe real data.
- Secure/HttpOnly/SameSite cookies, proxy header handling, security headers, `no-store` on pages.
- SQLite WAL + busy timeout for multiple workers; gunicorn with `--preload`.
- `/health` now checks the database (503 on failure).

## Still to do (files I didn't have)

- Settings page: hide the "Reset / Re-seed Demo Data" button when `demo_mode` is false
  (`{% if demo_mode %}...{% endif %}`); otherwise it shows a 403 in production.
- Login rate limiting (e.g. Flask-Limiter on `/auth/login`) is not present.
- If you ever ran with demo data, delete the `admin`/`caregiver1`/`caregiver2` demo accounts.
- Set `TZ` to the home's timezone; shift windows and "overdue" use server local time.
- Back up the volume regularly, e.g.
  `docker compose exec web python -c "import sqlite3;s=sqlite3.connect('/data/eldermed.db');d=sqlite3.connect('/data/backup.db');s.backup(d)"`
- Pin exact versions with `pip freeze` once it runs cleanly.
- Not run end-to-end here: the blueprints, templates and static files weren't uploaded.

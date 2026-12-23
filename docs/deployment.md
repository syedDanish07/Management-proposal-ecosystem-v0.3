# Deployment — Company A Management Proposal Ecosystem

> Personal internship training project. Not an official Yayasan Sarawak system. Company A is fictional.

## 1. Two browser-accessible options

### Option A — Free managed PaaS (prototype / demo)

Deploy the app to a free managed platform (e.g. Render, Fly.io, Railway) plus free managed PostgreSQL and free private object storage.

- Browser: users open the public HTTPS URL — nothing installed on office computers.
- Limitations (stated honestly):
  - free tiers may sleep after inactivity (cold starts);
  - free databases / storage have caps and possible inactivity pauses;
  - no SLA; data may be lost if the instance is reclaimed;
  - SQLite on an ephemeral filesystem would lose data on redeploy — a persistent volume or managed database is required for anything beyond a demo.
- This is a prototype/demo option. See persistence-and-recovery.md for backup/recovery.

### Option B — Internal office machine / server (real internal use)

Run the same app with Docker Compose on an office machine/server and reach it over the LAN by browser.

    # On the office machine (Docker installed there once)
    docker compose up -d --build
    # Users open http://<office-server-ip>:8000

- Nothing installed on end-user computers — they only need a browser.
- Persistent volumes map data/, private_uploads/, resources/, reference/ to the host.
- Set a strong SECRET_KEY in docker-compose.yml before shared use.
- Take backups (scripts/backup.sh) and copy the backup folder off the machine (different drive/location).
- Use HTTPS (reverse proxy or internal certificate) if the network requires it; set SESSION_HTTPS_ONLY=true accordingly.

## 2. What was and was not exercised here

- The app was run and tested in GitHub Codespaces (Python 3.14, SQLite) — 29 tests passed.
- Backup and restore were exercised in Codespaces — manifest verified, restore completed, tests still passed.
- Docker build/run was NOT exercised in Codespaces — the Dockerfile and docker-compose.yml are provided for internal deployment and should be verified on the target machine before use.

## 3. Security checklist before any shared use

- Change SECRET_KEY from the default.
- Set SEED_DEMO_DATA=false unless demo accounts are wanted.
- Restrict access to the app URL (private network / firewall / login only).
- Never commit .env, the database, or private_uploads/.
- Do not use real company data during training/demo.

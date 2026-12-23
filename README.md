# Company A — Management Proposal Ecosystem

**Personal internship training project.** Not an official Yayasan Sarawak system. Company A is fictional. All accounts, data and proposals are fictional and for training/demonstration only.

## What is implemented

- **Authentication & RBAC** — session login (PBKDF2-SHA256, signed HTTPOnly cookie, CSRF), server-enforced roles: Employee, Supervisor, Administrator
- **Employee** — create proposals, REQ-01–REQ-10 intake form with per-requirement status, save drafts, evidence upload (private) and links, submit for review, revision loop, soft-delete with 3-dot menu and confirmation, in-app notifications
- **Supervisor** — review queue with AI gate status, full review page (answers, evidence, prior decisions), three decisions (Verified / Needs Revision / Insufficient Supporting Evidence), revision and clarification loops
- **AI pipeline (SIMULATED)** — Skill 01 draft → Skill 02 critique (MAJ/MIN) → Skill 03 verification gate, run manually on a Submitted proposal; outputs clearly labelled SIMULATED — NOT A REAL AI ASSESSMENT; pluggable provider interface; gate blocks supervisor decisions while awaiting revision
- **Administrator** — users management, department→reviewer routing, Knowledge Base management with versions and provenance (separate from Skill Files), Skill File versioning (originals immutable, hash-verified), audit log
- **Documents** — PDF and DOCX download; DRAFT — NOT VERIFIED banner until Verified; immutable verified snapshot (both formats) stored on Verified decision
- **Backup / recovery** — scripts/backup.sh (DB + uploads + skill files + KB + reference, with SHA-256 manifest) and scripts/restore.sh; exercised: manifest all OK, restore completed, 29 tests passed after restore
- **Docker** — Dockerfile and docker-compose.yml provided for internal LAN deployment (not exercised in Codespaces; verify on target machine)

## Setup (GitHub Codespaces or local Python 3.11+)

    pip install -r requirements.txt
    cp .env.example .env
    pytest -v
    python run.py

Open http://127.0.0.1:8000 locally, or the forwarded port 8000 URL in Codespaces.

## Demo accounts (fictional, local testing only)

| Role | Email | Password |
| :--- | :--- | :--- |
| Employee 1 | employee1@companya.example | DemoEmp1!2026 |
| Employee 2 | employee2@companya.example | DemoEmp2!2026 |
| Supervisor | supervisor1@companya.example | DemoSup1!2026 |
| Administrator | admin@companya.example | DemoAdmin!2026 |

## Repository layout

- reference/ — unmodified originals (build prompt, workbook, three Skill Files)
- resources/skill_files/ — byte-for-byte working copies of the three Skill Files
- resources/source_documents/ — copies of the original prompt and workbook
- resources/knowledge_base/ — separate KB store (content supplied by admin)
- app/ — FastAPI application (config, database, security, services, ai, templates, static)
- scripts/ — backup.sh, restore.sh
- docs/ — persistence-and-recovery.md, deployment.md
- tests/ — automated tests (29 passing)
- data/, private_uploads/ — runtime data (not committed)

## Honest status

- Simulated: AI pipeline outputs (SIMULATED — NOT A REAL AI ASSESSMENT).
- Not exercised: Docker build/run (provided, to verify on target machine).
- Knowledge Base: management UI built; actual KB content not supplied.
- Real AI provider: interface ready; only the simulated provider is implemented.
- Email notifications: in-app only; email is a future extension.
- PostgreSQL: schema is SQLite; a future switch would keep the same schema and add a migration step.

# Company A — Management Proposal Ecosystem (Milestone 0)

**This is a personal internship training project.** It is not an official Yayasan Sarawak system and is not commissioned, approved, endorsed, or intended for official deployment by Yayasan Sarawak. "Company A" is a fictional organisation used for training and demonstration. All accounts, names, departments and proposals are fictional.

**Current status:** Milestone 0 — working foundation (`v0.1.0-m0`).

## What works in Milestone 0

- FastAPI web application with server-rendered pages and SQLite persistence
- Session authentication (PBKDF2-SHA256 password hashing, signed HTTPOnly cookie, CSRF tokens)
- Server-side role-based access control for Employee, Supervisor and Administrator
- Employee: create a draft proposal, view own proposals, open own proposal detail
- Supervisor: review queue, record a review decision with comments
- Administrator: view users, skill-file SHA-256 hashes, methodology note and audit log
- Original Skill Files copied byte-for-byte into `resources/skill_files/` (originals untouched in `reference/`)
- Knowledge Base kept separate from Skill Files and currently empty (content not yet supplied)
- Automated tests for M0 (6 tests)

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

Set SEED_DEMO_DATA=false in .env to disable demo seeding. Change SECRET_KEY before any shared hosting.

## Methodology notes

- Governing system definition: FPPT has five components — Financial, Political, Physical readiness, Time, Testing.
- The original Skill Files describe FPPT with four components and place Testing under OSIT. Originals are preserved unchanged; the discrepancy is recorded in the database and shown on the Administrator dashboard.
- OSIT and FPPT remain provisional pending supervisor confirmation.

## Repository layout

- reference/ — unmodified original source materials (build prompt, workbook, three Skill Files)
- resources/skill_files/ — byte-for-byte working copies of the three Skill Files
- resources/source_documents/ — copies of the original prompt and workbook
- resources/knowledge_base/ — separate Knowledge Base store (currently empty)
- app/ — FastAPI application (config, database, security, services, templates, static)
- tests/ — automated tests
- data/ — SQLite database (runtime, not committed)
- private_uploads/ — private file storage (runtime, not committed)
- migrations/, scripts/ — reserved for later milestones

## Not yet implemented (pending)

- Milestone 1: full REQ-01–REQ-10 intake form, draft editing, evidence uploads
- Milestone 2: clarification/revision loop, in-app notifications
- Milestone 3: clearly-labelled simulated AI provider running the original Skill Files
- Milestone 4: admin user management, reviewer routing, Knowledge Base management
- Milestone 5: PDF and DOCX document generation
- Milestone 6: backup/recovery, Docker, deployment

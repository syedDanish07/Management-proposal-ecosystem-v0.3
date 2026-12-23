"""Company A — Management Proposal Ecosystem: SQLite database layer."""
import sqlite3
from datetime import datetime, timezone
from app.config import settings


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_db():
    settings.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    display_name TEXT NOT NULL,
    department TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('employee','supervisor','admin')),
    password_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    department TEXT NOT NULL,
    assigned_reviewer_id INTEGER REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'Draft',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL REFERENCES proposals(id),
    reviewer_id INTEGER NOT NULL REFERENCES users(id),
    decision TEXT NOT NULL,
    comments TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER,
    action TEXT NOT NULL,
    entity TEXT,
    entity_id TEXT,
    detail TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS skill_files (
    filename TEXT PRIMARY KEY,
    sha256 TEXT NOT NULL,
    version TEXT NOT NULL,
    read_only INTEGER NOT NULL DEFAULT 1,
    loaded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS methodology_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    note TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS requirement_definitions (
    code TEXT PRIMARY KEY,
    framework TEXT NOT NULL,
    question TEXT NOT NULL,
    requirement_type TEXT NOT NULL
);


CREATE TABLE IF NOT EXISTS proposal_answers (
    proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    req_code TEXT NOT NULL,
    answer TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (proposal_id, req_code)
);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    req_code TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('file','link')),
    label TEXT NOT NULL DEFAULT '',
    link_url TEXT,
    stored_name TEXT,
    original_name TEXT,
    uploaded_by INTEGER REFERENCES users(id),
    uploaded_at TEXT NOT NULL
);



CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    proposal_id TEXT,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);



CREATE TABLE IF NOT EXISTS draft_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    content TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'simulated',
    is_simulated INTEGER NOT NULL DEFAULT 1,
    skill_files_sha TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS critique_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    draft_version INTEGER NOT NULL,
    issue_id TEXT NOT NULL,
    severity TEXT NOT NULL CHECK(severity IN ('MAJ','MIN')),
    location TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    finding TEXT NOT NULL,
    remediation TEXT NOT NULL DEFAULT '',
    resolution_state TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS verification_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    draft_version INTEGER NOT NULL,
    gate_status TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    checklist_json TEXT NOT NULL DEFAULT '',
    directives_json TEXT NOT NULL DEFAULT '',
    is_simulated INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);



CREATE TABLE IF NOT EXISTS reviewer_routing (
    department TEXT PRIMARY KEY,
    reviewer_id INTEGER NOT NULL REFERENCES users(id),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    provenance TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS kb_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    content TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_type TEXT NOT NULL,
    proposal_id TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);



CREATE TABLE IF NOT EXISTS skill_file_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    filename TEXT NOT NULL,
    version_label TEXT NOT NULL,
    content TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);



CREATE TABLE IF NOT EXISTS document_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
    review_id INTEGER,
    pdf_path TEXT NOT NULL,
    docx_path TEXT NOT NULL,
    created_at TEXT NOT NULL
);

"""


def init_db():
    conn = get_db()
    conn.executescript(SCHEMA)
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(proposals)").fetchall()]
    if "submitted_at" not in cols:
        conn.execute("ALTER TABLE proposals ADD COLUMN submitted_at TEXT")
    vr_cols = [r["name"] for r in conn.execute("PRAGMA table_info(verification_reports)").fetchall()]
    if "superseded" not in vr_cols:
        conn.execute("ALTER TABLE verification_reports ADD COLUMN superseded INTEGER NOT NULL DEFAULT 0")
    conn.commit()
    return conn

"""Company A — Management Proposal Ecosystem: demo seed data.

All accounts, names, departments and proposals below are fictional and
exist only for training and demonstration.
"""
import hashlib
from app.config import settings
from app.database import utcnow
from app.security import hash_password


def sha256_file(path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()


DEMO_USERS = [
    ("employee1@companya.example", "Alex Tan", "Operations", "employee", "DemoEmp1!2026"),
    ("employee2@companya.example", "Bella Wong", "Finance", "employee", "DemoEmp2!2026"),
    ("supervisor1@companya.example", "Chris Lim", "Management", "supervisor", "DemoSup1!2026"),
    ("admin@companya.example", "Dana Ali", "IT", "admin", "DemoAdmin!2026"),
]

REQUIREMENTS = [
    ("REQ-01", "OSIT Objective + SMART", "What problem are you trying to solve?", "Mandatory"),
    ("REQ-02", "OSIT Objective + SMART", "What do you want to achieve, and by when?", "Mandatory"),
    ("REQ-03", "OSIT Objective + SMART", "What resources do you have and need?", "Mandatory"),
    ("REQ-04", "OSIT Strategy", "What alternative solutions have you considered, and why did you choose your preferred solution?", "Mandatory"),
    ("REQ-05", "OSIT Strategy + PESTLE", "Are there any external factors or rules that could affect your proposal?", "Conditional"),
    ("REQ-06", "OSIT Implementation + FPPT Physical readiness", "Who will carry out the work, and what equipment or facilities are needed?", "Mandatory"),
    ("REQ-07", "OSIT Implementation + FPPT Financial", "How much will it cost, and where will the funding come from?", "Mandatory"),
    ("REQ-08", "OSIT Implementation + FPPT Political", "Who will be affected, and whose approval is needed?", "Mandatory"),
    ("REQ-09", "OSIT Implementation + FPPT Time", "What is your proposed timeline?", "Mandatory"),
    ("REQ-10", "OSIT Testing + FPPT Testing", "How will you check whether the proposal is successful?", "Mandatory"),
]


def seed_all(conn):
    for email, name, dept, role, pw in DEMO_USERS:
        if not conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
            conn.execute(
                "INSERT INTO users (email, display_name, department, role, password_hash) VALUES (?,?,?,?,?)",
                (email, name, dept, role, hash_password(pw)),
            )

    emp1 = conn.execute("SELECT id FROM users WHERE email = ?", ("employee1@companya.example",)).fetchone()["id"]
    sup1 = conn.execute("SELECT id FROM users WHERE email = ?", ("supervisor1@companya.example",)).fetchone()["id"]

    if not conn.execute("SELECT id FROM proposals WHERE id = ?", ("PRP-DEMO0001",)).fetchone():
        conn.execute(
            "INSERT INTO proposals (id, title, owner_id, department, assigned_reviewer_id, status, created_at) VALUES (?,?,?,?,?,?,?)",
            ("PRP-DEMO0001", "Demo: Office Supplies Process Review", emp1, "Operations", sup1, "Draft", utcnow()),
        )

    for code, fw, q, rt in REQUIREMENTS:
        conn.execute(
            "INSERT OR IGNORE INTO requirement_definitions (code, framework, question, requirement_type) VALUES (?,?,?,?)",
            (code, fw, q, rt),
        )

    if not conn.execute("SELECT id FROM methodology_notes WHERE topic = ?", ("FPPT_DISCREPANCY",)).fetchone():
        conn.execute(
            "INSERT INTO methodology_notes (topic, note) VALUES (?,?)",
            ("FPPT_DISCREPANCY",
             "Governing system definition: FPPT has 5 components (Financial, Political, Physical readiness, Time, Testing). "
             "Original Skill Files describe 4 components and place Testing under OSIT. Originals preserved unchanged."),
        )

    for p in sorted(settings.SKILL_FILES_DIR.glob("*.md")):
        conn.execute(
            "INSERT OR REPLACE INTO skill_files (filename, sha256, version, read_only, loaded_at) VALUES (?,?,?,?,?)",
            (p.name, sha256_file(p), "v0.1", 1, utcnow()),
        )

    conn.commit()

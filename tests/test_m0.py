"""Milestone 0 acceptance tests — Company A Management Proposal Ecosystem."""
import os
import re
import tempfile
from pathlib import Path

TMP_DB = Path(tempfile.gettempdir()) / "mpe_m0_test.db"
if TMP_DB.exists():
    TMP_DB.unlink()
os.environ["MPE_DB_PATH"] = str(TMP_DB)
os.environ["SEED_DEMO_DATA"] = "true"

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import get_db  # noqa: E402
from app.services.bootstrap import sha256_file  # noqa: E402




def _run_ai_for(client, pid):
    """Employee runs AI on a submitted proposal so the gate becomes FORMATTED FOR HUMAN VERIFICATION."""
    tok = csrf_from(client.get(f"/proposals/{pid}/edit").text)
    client.post(f"/proposals/{pid}/run-ai", data={"csrf_token": tok}, follow_redirects=False)


def csrf_from(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "csrf token not found in page"
    return m.group(1)


def login(client, email: str, password: str):
    r = client.get("/login")
    tok = csrf_from(r.text)
    r = client.post("/login", data={"email": email, "password": password, "csrf_token": tok}, follow_redirects=False)
    assert r.status_code == 303, f"login failed for {email}: {r.status_code} {r.text[:200]}"


def logout(client):
    r = client.get("/employee")
    tok = csrf_from(r.text) if 'csrf_token' in r.text else csrf_from(client.get("/login").text)
    client.post("/logout", data={"csrf_token": tok}, follow_redirects=False)


def test_health():
    with TestClient(app) as c:
        r = c.get("/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


def test_login_and_role_dashboards():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        assert c.get("/employee").status_code == 200
        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        assert c.get("/supervisor").status_code == 200
        logout(c)
        login(c, "admin@companya.example", "DemoAdmin!2026")
        assert c.get("/admin").status_code == 200


def test_employee_cannot_view_other_employee_proposal():
    with TestClient(app) as c:
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        r = c.get("/proposals/PRP-DEMO0001")
        assert r.status_code == 403, f"expected 403, got {r.status_code}"
        logout(c)
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        r = c.get("/proposals/PRP-DEMO0001")
        assert r.status_code == 200


def test_unauthorised_users_cannot_record_review_decision():
    with TestClient(app) as c:
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Verified — Ready for Delivery", "comments": "x", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 403, f"employee should be blocked, got {r.status_code}"
        logout(c)
        login(c, "admin@companya.example", "DemoAdmin!2026")
        tok = csrf_from(c.get("/admin").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Verified — Ready for Delivery", "comments": "x", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 403, f"admin should be blocked, got {r.status_code}"
        logout(c)
        # the proposal must be Submitted before a supervisor decision is allowed
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        d = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            d[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=d, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        _run_ai_for(c, "PRP-DEMO0001")
        logout(c)

        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Needs Revision", "comments": "Add cost evidence", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 303, f"supervisor should succeed, got {r.status_code}"


def test_skill_files_preserved_and_hash_matches():
    with TestClient(app):
        conn = get_db()
        rows = [dict(r) for r in conn.execute("SELECT * FROM skill_files").fetchall()]
        conn.close()
        assert len(rows) == 3, f"expected 3 skill files, got {len(rows)}"
        for row in rows:
            p = settings.SKILL_FILES_DIR / row["filename"]
            assert p.exists()
            assert sha256_file(p) == row["sha256"]


def test_fppt_five_component_note_and_kb_separate():
    with TestClient(app):
        conn = get_db()
        note = conn.execute("SELECT note FROM methodology_notes WHERE topic='FPPT_DISCREPANCY'").fetchone()
        conn.close()
        assert note
        assert "Financial, Political, Physical readiness, Time, Testing" in note["note"]
        assert settings.KNOWLEDGE_BASE_DIR != settings.SKILL_FILES_DIR


def test_delete_proposal_soft_delete_owner_only():
    with TestClient(app) as c:
        # Employee 2 tries to delete Employee 1's demo proposal -> must be blocked
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/employee/proposals/PRP-DEMO0001/delete", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 403, f"employee2 should be blocked, got {r.status_code}"
        logout(c)

        # Employee 1 creates a new draft, then soft-deletes it
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/employee/proposals", data={"title": "Typo Draft To Delete", "csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        page = c.get("/employee").text
        import re as _re
        m = _re.search(r"/employee/proposals/(PRP-[A-Z0-9]+)/delete", page)
        assert m, "delete form not found for new draft"
        new_pid = m.group(1)
        tok = csrf_from(page)
        r = c.post(f"/employee/proposals/{new_pid}/delete", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303, f"owner delete failed: {r.status_code}"
        # hidden from employee list
        page_after = c.get("/employee").text
        assert new_pid not in page_after, "deleted proposal still visible to employee"
        # record still exists in DB with status Deleted
        from app.database import get_db
        conn = get_db()
        row = conn.execute("SELECT status FROM proposals WHERE id=?", (new_pid,)).fetchone()
        audit_row = conn.execute("SELECT action, detail FROM audit_log WHERE entity_id=? AND action='DELETE_PROPOSAL'", (new_pid,)).fetchone()
        conn.close()
        assert row is not None and row["status"] == "Deleted"
        assert audit_row is not None


def test_requirements_seed_even_when_demo_data_disabled():
    from app.config import settings as _s
    import tempfile
    from pathlib import Path

    original_flag = _s.SEED_DEMO_DATA
    original_db = _s.DB_PATH
    tmp = Path(tempfile.gettempdir()) / "mpe_seed_test.db"
    if tmp.exists():
        tmp.unlink()
    _s.SEED_DEMO_DATA = False
    _s.DB_PATH = tmp
    try:
        from app.database import init_db
        from app.services.bootstrap import seed_all
        conn = init_db()
        seed_all(conn)
        n_req = conn.execute("SELECT COUNT(*) AS n FROM requirement_definitions").fetchone()["n"]
        n_users = conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
        conn.close()
        assert n_req == 10, f"expected 10 REQ definitions even with demo off, got {n_req}"
        assert n_users == 0, f"expected 0 demo users with demo off, got {n_users}"
    finally:
        _s.SEED_DEMO_DATA = original_flag
        _s.DB_PATH = original_db

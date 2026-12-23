"""Milestone 3 tests — simulated AI pipeline (Skill 01 → 02 → 03)."""
import re
from fastapi.testclient import TestClient
from app.main import app
from app.database import get_db
from app.services.bootstrap import sha256_file
from app.config import settings


def csrf_from(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "csrf token not found"
    return m.group(1)


def login(client, email, password):
    r = client.get("/login")
    tok = csrf_from(r.text)
    r = client.post("/login", data={"email": email, "password": password, "csrf_token": tok}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]


def fill_and_submit(client, pid):
    tok = csrf_from(client.get(f"/proposals/{pid}/edit").text)
    data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
    for i in range(1, 11):
        data[f"ans_REQ-{i:02d}"] = f"Answer {i:02d}"
    client.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
    tok = csrf_from(client.get(f"/proposals/{pid}/edit").text)
    client.post(f"/proposals/{pid}/submit", data={"csrf_token": tok}, follow_redirects=False)


def test_ai_requires_submitted_status():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 409, f"expected 409 on Draft, got {r.status_code}"


def test_ai_pipeline_runs_and_labels_simulated():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_and_submit(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        page = c.get("/proposals/PRP-DEMO0001/ai-result").text
        assert "SIMULATED — NOT A REAL AI ASSESSMENT" in page
        conn = get_db()
        drafts = conn.execute("SELECT * FROM draft_versions WHERE proposal_id='PRP-DEMO0001'").fetchall()
        findings = conn.execute("SELECT * FROM critique_findings WHERE proposal_id='PRP-DEMO0001'").fetchall()
        reports = conn.execute("SELECT * FROM verification_reports WHERE proposal_id='PRP-DEMO0001'").fetchall()
        conn.close()
        assert len(drafts) >= 1
        assert drafts[0]["is_simulated"] == 1
        assert len(findings) >= 1
        assert len(reports) >= 1
        assert reports[0]["gate_status"] == "FORMATTED FOR HUMAN VERIFICATION"


def test_ai_gate_returns_for_revision_when_mandatory_missing():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        # Fill all mandatory except REQ-01, force Submitted status directly in DB
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(2, 11):
            data[f"ans_REQ-{i:02d}"] = f"Answer {i:02d}"
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        conn = get_db()
        conn.execute("UPDATE proposals SET status='Submitted' WHERE id='PRP-DEMO0001'")
        conn.commit(); conn.close()
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        conn = get_db()
        rep = conn.execute("SELECT gate_status FROM verification_reports WHERE proposal_id='PRP-DEMO0001' ORDER BY id DESC LIMIT 1").fetchone()
        conn.close()
        assert rep["gate_status"] == "RETURNED FOR REVISION"


def test_skill_files_unchanged_after_ai_run():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        conn = get_db()
        rows = conn.execute("SELECT filename, sha256 FROM skill_files").fetchall()
        conn.close()
        assert len(rows) == 3
        for row in rows:
            assert sha256_file(settings.SKILL_FILES_DIR / row["filename"]) == row["sha256"]


def test_other_employee_cannot_run_ai():
    with TestClient(app) as c:
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 403

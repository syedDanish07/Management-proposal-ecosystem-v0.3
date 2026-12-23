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
        data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
    client.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
    # attach evidence link for every REQ so the AI quality gate passes
    for i in range(1, 11):
        tok2 = csrf_from(client.get(f"/proposals/{pid}/edit").text)
        client.post(f"/proposals/{pid}/evidence",
                    data={"csrf_token": tok2, "req_code": f"REQ-{i:02d}", "link_url": f"https://example.org/ev{i:02d}"},
                    follow_redirects=False)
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


def _insert_gate(proposal_id: str, gate: str):
    conn = get_db()
    v = conn.execute("SELECT COALESCE(MAX(draft_version),0)+1 AS v FROM verification_reports WHERE proposal_id=?", (proposal_id,)).fetchone()["v"]
    conn.execute(
        "INSERT INTO verification_reports (proposal_id, draft_version, gate_status, summary, checklist_json, directives_json, is_simulated, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (proposal_id, v, gate, "test gate", "{}", "[]", 1, "2026-01-01T00:00:00+00:00"),
    )
    conn.commit(); conn.close()


def test_ai_gate_returned_for_revision_blocks_supervisor_decision():
    with TestClient(app) as c:
        # employee fills everything and submits
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)

        # simulate a gate that returned for revision
        _insert_gate("PRP-DEMO0001", "RETURNED FOR REVISION")

        # supervisor cannot record a decision
        r = c.get("/login"); tok = csrf_from(r.text)
        c.post("/login", data={"email": "supervisor1@companya.example", "password": "DemoSup1!2026", "csrf_token": tok}, follow_redirects=False)
        page = c.get("/supervisor").text
        assert "Waiting for changes" in page
        tok = csrf_from(page)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Needs Revision", "comments": "x", "csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303, f"expected redirect when gate returned for revision, got {r.status_code}"
        assert "error=awaiting_revision" in r.headers.get("location", "")


def test_run_ai_refused_when_mandatory_missing():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        # submit with all answers, then blank one mandatory directly in DB and try run-ai
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        conn = get_db()
        conn.execute("UPDATE proposal_answers SET answer='' WHERE proposal_id='PRP-DEMO0001' AND req_code='REQ-01'")
        conn.commit(); conn.close()
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        assert "error=missing" in r.headers.get("location", "")


def test_run_ai_creates_gate_when_complete():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        rep = conn.execute("SELECT gate_status FROM verification_reports WHERE proposal_id='PRP-DEMO0001' ORDER BY id DESC LIMIT 1").fetchone()
        conn.close()
        assert rep is not None and rep["gate_status"] in ("FORMATTED FOR HUMAN VERIFICATION", "RETURNED FOR REVISION")


def test_gate_returned_for_revision_unlocks_editing():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        # fill all mandatory except leave REQ-05 (conditional) empty -> AI draft contains [Missing Data] -> MAJ -> gate returns for revision
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        data["ans_REQ-05"] = ""   # conditional requirement left empty
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/run-ai", data={"csrf_token": tok}, follow_redirects=False)

        conn = get_db()
        st = conn.execute("SELECT status FROM proposals WHERE id='PRP-DEMO0001'").fetchone()["status"]
        conn.close()
        assert st == "Needs Revision", f"expected Needs Revision after gate returned, got {st}"

        # employee can now edit again (not stuck)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/edit", data={"csrf_token": tok, "title": "Demo: Office Supplies Process Review", "ans_REQ-05": "Some external factor"}, follow_redirects=False)
        assert r.status_code == 303, f"expected edit to be allowed after Needs Revision, got {r.status_code}"

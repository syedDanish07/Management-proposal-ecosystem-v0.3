"""Milestone 2 tests — submit gate, lock, decisions, notifications, revision loop."""
import os
import re
import tempfile
from pathlib import Path

TMP_DB = Path(tempfile.gettempdir()) / "mpe_m2_test.db"
if TMP_DB.exists():
    TMP_DB.unlink()
os.environ["MPE_DB_PATH"] = str(TMP_DB)
os.environ["SEED_DEMO_DATA"] = "true"

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.database import get_db  # noqa: E402




def _run_ai_for(client, pid):
    """Employee runs AI on a submitted proposal so the gate becomes FORMATTED FOR HUMAN VERIFICATION."""
    tok = csrf_from(client.get(f"/proposals/{pid}/edit").text)
    client.post(f"/proposals/{pid}/run-ai", data={"csrf_token": tok}, follow_redirects=False)


def csrf_from(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "csrf token not found"
    return m.group(1)


def login(client, email, password):
    r = client.get("/login")
    tok = csrf_from(r.text)
    r = client.post("/login", data={"email": email, "password": password, "csrf_token": tok}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]


def logout(client):
    for url in ("/employee", "/supervisor", "/admin", "/notifications"):
        r = client.get(url, follow_redirects=False)
        if r.status_code == 200 and "csrf_token" in r.text:
            tok = csrf_from(r.text)
            client.post("/logout", data={"csrf_token": tok}, follow_redirects=False)
            return


def fill_all(client, pid, na_req05=False):
    tok = csrf_from(client.get(f"/proposals/{pid}/edit").text)
    data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
    for i in range(1, 11):
        data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
    if na_req05:
        data["ans_REQ-05"] = "N/A"
    r = client.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
    # attach evidence link for every REQ so the AI quality gate passes
    for i in range(1, 11):
        tok2 = csrf_from(client.get(f"/proposals/{pid}/edit").text)
        client.post(f"/proposals/{pid}/evidence",
                    data={"csrf_token": tok2, "req_code": f"REQ-{i:02d}", "link_url": f"https://example.org/ev{i:02d}"},
                    follow_redirects=False)
    return r


def test_submit_blocked_when_mandatory_missing():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303, f"expected redirect when mandatory missing, got {r.status_code}"
        assert "error=missing" in r.headers.get("location", "")
        conn = get_db()
        st = conn.execute("SELECT status FROM proposals WHERE id='PRP-DEMO0001'").fetchone()["status"]
        conn.close()
        assert st == "Draft", f"proposal should stay Draft, got {st}"


def test_submit_success_and_lock_and_notify_supervisor():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_all(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        st = conn.execute("SELECT status FROM proposals WHERE id='PRP-DEMO0001'").fetchone()["status"]
        conn.close()
        assert st == "Submitted"
        # editing locked
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/edit", data={"csrf_token": tok, "title": "hack"}, follow_redirects=False)
        assert r.status_code == 409
        logout(c)

        # supervisor has a notification
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        page = c.get("/notifications").text
        assert "PRP-DEMO0001" in page


def test_supervisor_decision_notifies_owner_and_revision_allows_edit():
    with TestClient(app) as c:
        # submit first (required before a supervisor decision)
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        d = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            d[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=d, follow_redirects=False)
        for i in range(1, 11):
            tok2 = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
            c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok2, "req_code": f"REQ-{i:02d}", "link_url": f"https://example.org/ev{i:02d}"},
                   follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        _run_ai_for(c, "PRP-DEMO0001")
        logout(c)

        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Needs Revision", "comments": "Add cost evidence", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 303
        logout(c)

        login(c, "employee1@companya.example", "DemoEmp1!2026")
        page = c.get("/notifications").text
        assert "Needs Revision" in page
        # now editable again
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/edit", data={"csrf_token": tok, "title": "Demo: Office Supplies Process Review", "ans_REQ-01": "Revised"}, follow_redirects=False)
        assert r.status_code == 303


def test_other_employee_cannot_submit():
    with TestClient(app) as c:
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 403


def test_supervisor_can_view_review_page_with_answers_and_evidence():
    with TestClient(app) as c:
        # employee fills answers + evidence and submits
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_all(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/evidence",
               data={"csrf_token": tok, "req_code": "REQ-01", "link_url": "https://example.org/ev"},
               follow_redirects=False)
        page = c.get("/proposals/PRP-DEMO0001/edit").text
        tok = csrf_from(page)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        logout(c)

        # supervisor opens the review page and sees answers + evidence
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        r = c.get("/supervisor/proposals/PRP-DEMO0001")
        assert r.status_code == 200
        assert "Detailed test answer for REQ-01" in r.text
        assert "https://example.org/ev" in r.text
        assert "Record decision" in r.text
        logout(c)

        # employee cannot open the supervisor review page
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        r = c.get("/supervisor/proposals/PRP-DEMO0001")
        assert r.status_code == 403


def test_notifications_unread_count_api():
    with TestClient(app) as c:
        # unauthenticated -> 0
        r = c.get("/api/notifications/unread-count")
        assert r.status_code == 200
        assert r.json()["count"] == 0

        # supervisor has an unread notification after employee submits
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_all(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        logout(c)

        r = c.get("/login"); tok = csrf_from(r.text)
        c.post("/login", data={"email": "supervisor1@companya.example", "password": "DemoSup1!2026", "csrf_token": tok}, follow_redirects=False)
        r = c.get("/api/notifications/unread-count")
        assert r.status_code == 200
        assert r.json()["count"] >= 1

        # employee2 has no unread notifications
        logout(c)
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        r = c.get("/api/notifications/unread-count")
        assert r.status_code == 200
        assert r.json()["count"] == 0


def test_evidence_download_permissions():
    with TestClient(app) as c:
        # owner uploads a file
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-01", "link_url": ""},
                   files={"file": ("evidence.txt", b"hello evidence", "text/plain")},
                   follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        ev = conn.execute("SELECT id FROM evidence WHERE proposal_id='PRP-DEMO0001' AND kind='file' ORDER BY id DESC LIMIT 1").fetchone()
        conn.close()
        assert ev is not None
        eid = ev["id"]
        # owner can download
        r = c.get(f"/proposals/PRP-DEMO0001/evidence/{eid}")
        assert r.status_code == 200
        assert r.content == b"hello evidence"
        logout(c)

        # another employee cannot
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        r = c.get(f"/proposals/PRP-DEMO0001/evidence/{eid}")
        assert r.status_code == 403
        logout(c)

        # supervisor can download
        r = c.get("/login"); tok = csrf_from(r.text)
        c.post("/login", data={"email": "supervisor1@companya.example", "password": "DemoSup1!2026", "csrf_token": tok}, follow_redirects=False)
        r = c.get(f"/proposals/PRP-DEMO0001/evidence/{eid}")
        assert r.status_code == 200
        assert r.content == b"hello evidence"


def test_supervisor_cannot_decide_on_unsubmitted_draft():
    with TestClient(app) as c:
        # proposal PRP-DEMO0001 is a Draft by default (seeded) — no submission
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Verified — Ready for Delivery", "comments": "x", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 303, f"supervisor should be redirected when deciding on a Draft, got {r.status_code}"
        assert "error=not_submitted" in r.headers.get("location", "")
        conn = get_db()
        st = conn.execute("SELECT status FROM proposals WHERE id='PRP-DEMO0001'").fetchone()["status"]
        conn.close()
        assert st == "Draft", f"proposal should stay Draft, got {st}"
def test_resubmit_supersedes_gate_and_blocks_decision_until_ai_reruns():
    """Workflow rule: resubmit after Needs Revision invalidates the old AI gate.
    Supervisor decision must be 409 until AI is re-run on the new submission."""
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_all(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        _run_ai_for(c, "PRP-DEMO0001")

        # Sanity: gate is passing now
        conn = get_db()
        gate = conn.execute(
            "SELECT gate_status FROM verification_reports WHERE proposal_id=? AND superseded=0 "
            "ORDER BY draft_version DESC, id DESC LIMIT 1",
            ("PRP-DEMO0001",),
        ).fetchone()["gate_status"]
        conn.close()
        assert gate == "FORMATTED FOR HUMAN VERIFICATION"

        # Supervisor returns for revision
        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post(
            "/supervisor/proposals/PRP-DEMO0001/decision",
            data={"decision": "Needs Revision", "comments": "Fix budget", "csrf_token": tok},
            follow_redirects=False,
        )
        assert r.status_code == 303

        # Employee resubmits — old report must be superseded
        logout(c)
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303

        conn = get_db()
        old = conn.execute(
            "SELECT superseded FROM verification_reports WHERE proposal_id=? ORDER BY id DESC LIMIT 1",
            ("PRP-DEMO0001",),
        ).fetchone()
        conn.close()
        assert old["superseded"] == 1

        # Supervisor decision must now be 409 (no current gate)
        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post(
            "/supervisor/proposals/PRP-DEMO0001/decision",
            data={"decision": "Verified — Ready for Delivery", "comments": "x", "csrf_token": tok},
            follow_redirects=False,
        )
        assert r.status_code == 303
        assert "error=gate_not_passed" in r.headers.get("location", "")

        # Employee re-runs AI → gate passes → decision allowed
        logout(c)
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        _run_ai_for(c, "PRP-DEMO0001")

        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post(
            "/supervisor/proposals/PRP-DEMO0001/decision",
            data={"decision": "Verified — Ready for Delivery", "comments": "x", "csrf_token": tok},
            follow_redirects=False,
        )
        assert r.status_code == 303

def test_needs_revision_supersedes_current_gate_report():
    """When a supervisor records Needs Revision, the current verification report
    must be superseded immediately, so the proposal sits with no current gate."""
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_all(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        _run_ai_for(c, "PRP-DEMO0001")

        conn = get_db()
        gate = conn.execute(
            "SELECT gate_status FROM verification_reports WHERE proposal_id=? AND superseded=0 "
            "ORDER BY draft_version DESC, id DESC LIMIT 1",
            ("PRP-DEMO0001",),
        ).fetchone()["gate_status"]
        conn.close()
        assert gate == "FORMATTED FOR HUMAN VERIFICATION"

        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post(
            "/supervisor/proposals/PRP-DEMO0001/decision",
            data={"decision": "Needs Revision", "comments": "Please revise", "csrf_token": tok},
            follow_redirects=False,
        )
        assert r.status_code == 303

        # The passing report that belonged to the rejected submission must now be superseded
        conn = get_db()
        active = conn.execute(
            "SELECT COUNT(*) AS n FROM verification_reports WHERE proposal_id=? AND superseded=0",
            ("PRP-DEMO0001",),
        ).fetchone()["n"]
        conn.close()
        assert active == 0, f"expected no active gate report after Needs Revision, got {active}"
def test_decision_redirects_to_review_with_recorded_banner():
    """After recording a decision, supervisor is redirected back to the review page
    with a recorded banner, not raw JSON and not the queue."""
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_all(c, "PRP-DEMO0001")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        _run_ai_for(c, "PRP-DEMO0001")

        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post(
            "/supervisor/proposals/PRP-DEMO0001/decision",
            data={"decision": "Needs Revision", "comments": "Fix it", "csrf_token": tok},
            follow_redirects=False,
        )
        assert r.status_code == 303
        loc = r.headers.get("location", "")
        assert "/supervisor/proposals/PRP-DEMO0001?recorded=revision" in loc

        page = c.get("/supervisor/proposals/PRP-DEMO0001?recorded=revision").text
        assert "Decision recorded" in page
        assert "sent back for revision" in page

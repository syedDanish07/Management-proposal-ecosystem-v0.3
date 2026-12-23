"""Milestone 5 tests — PDF and DOCX generation + verified snapshot."""
import io
import re
from fastapi.testclient import TestClient
from docx import Document
from app.main import app
from app.database import get_db


def csrf_from(html: str) -> str:
    m = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert m, "csrf token not found"
    return m.group(1)


def login(client, email, password):
    r = client.get("/login")
    tok = csrf_from(r.text)
    r = client.post("/login", data={"email": email, "password": password, "csrf_token": tok}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]




def _run_ai_for(client, pid):
    """Employee runs AI on a submitted proposal so the gate becomes FORMATTED FOR HUMAN VERIFICATION."""
    tok = csrf_from(client.get(f"/proposals/{pid}/edit").text)
    client.post(f"/proposals/{pid}/run-ai", data={"csrf_token": tok}, follow_redirects=False)


def docx_text(data: bytes) -> str:
    d = Document(io.BytesIO(data))
    return "\n".join(p.text for p in d.paragraphs)


def fill_submit(c, pid):
    tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
    data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
    for i in range(1, 11):
        data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
    c.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
    for i in range(1, 11):
        tok2 = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        c.post(f"/proposals/{pid}/evidence",
               data={"csrf_token": tok2, "req_code": f"REQ-{i:02d}", "link_url": f"https://example.org/ev{i:02d}"},
               follow_redirects=False)
    tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
    c.post(f"/proposals/{pid}/submit", data={"csrf_token": tok}, follow_redirects=False)


def test_owner_can_download_draft_pdf_and_docx_with_not_verified_banner():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_submit(c, "PRP-DEMO0001")
        r = c.get("/proposals/PRP-DEMO0001/document.pdf")
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("application/pdf")
        assert r.content[:4] == b"%PDF"
        r = c.get("/proposals/PRP-DEMO0001/document.docx")
        assert r.status_code == 200
        assert "wordprocessingml" in r.headers["content-type"]
        txt = docx_text(r.content)
        assert "DRAFT — NOT VERIFIED" in txt
        assert "Detailed test answer for REQ-01" in txt


def test_other_employee_gets_403_on_documents():
    with TestClient(app) as c:
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        assert c.get("/proposals/PRP-DEMO0001/document.pdf").status_code == 403
        assert c.get("/proposals/PRP-DEMO0001/document.docx").status_code == 403


def test_verified_decision_creates_snapshot_and_verified_banner():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        fill_submit(c, "PRP-DEMO0001")
        _run_ai_for(c, "PRP-DEMO0001")
        # supervisor records Verified
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Verified — Ready for Delivery", "comments": "Looks good", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        st = conn.execute("SELECT status FROM proposals WHERE id='PRP-DEMO0001'").fetchone()["status"]
        snap = conn.execute("SELECT * FROM document_snapshots WHERE proposal_id='PRP-DEMO0001'").fetchone()
        conn.close()
        assert st == "Verified"
        assert snap is not None
        # employee downloads: docx now shows HUMAN-VERIFIED PROPOSAL
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        r = c.get("/proposals/PRP-DEMO0001/document.docx")
        txt = docx_text(r.content)
        assert "HUMAN-VERIFIED PROPOSAL" in txt
        assert "DRAFT — NOT VERIFIED" not in txt


def test_verified_proposal_is_locked():
    with TestClient(app) as c:
        # employee fills + submits
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        # add evidence for every REQ before submitting (AI quality gate checks all)
        for i in range(1, 11):
            tok2 = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
            c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok2, "req_code": f"REQ-{i:02d}", "link_url": f"https://example.org/ev{i:02d}"},
                   follow_redirects=False)
        # also add one file evidence on REQ-01 (used later by delete test)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/evidence",
               data={"csrf_token": tok, "req_code": "REQ-01", "link_url": ""},
               files={"file": ("ev.txt", b"data", "text/plain")}, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        _run_ai_for(c, "PRP-DEMO0001")
        conn = get_db()
        eid = conn.execute("SELECT id FROM evidence WHERE proposal_id='PRP-DEMO0001' AND kind='file' ORDER BY id DESC LIMIT 1").fetchone()["id"]
        conn.close()
        # sign out employee
        r = c.get("/proposals/PRP-DEMO0001/edit")
        tok = csrf_from(r.text)
        c.post("/logout", data={"csrf_token": tok}, follow_redirects=False)

        # supervisor verifies
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        tok = csrf_from(c.get("/supervisor").text)
        r = c.post("/supervisor/proposals/PRP-DEMO0001/decision",
                   data={"decision": "Verified — Ready for Delivery", "comments": "ok", "csrf_token": tok},
                   follow_redirects=False)
        assert r.status_code == 303
        # sign out supervisor
        r = c.get("/supervisor")
        tok = csrf_from(r.text)
        c.post("/logout", data={"csrf_token": tok}, follow_redirects=False)

        # employee tries to modify a Verified proposal -> all 409
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-02", "link_url": "https://example.org/x"},
                   follow_redirects=False)
        assert r.status_code == 409, f"add evidence on Verified should be 409, got {r.status_code}"
        r = c.post(f"/proposals/PRP-DEMO0001/evidence/{eid}/delete", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 409, f"delete evidence on Verified should be 409, got {r.status_code}"
        r = c.post("/employee/proposals/PRP-DEMO0001/delete", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 409, f"delete proposal on Verified should be 409, got {r.status_code}"

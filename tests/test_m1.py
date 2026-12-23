"""Milestone 1 tests — REQ-01–REQ-10 form, answer saving, evidence uploads."""
import os
import re
import tempfile
from pathlib import Path

TMP_DB = Path(tempfile.gettempdir()) / "mpe_m1_test.db"
if TMP_DB.exists():
    TMP_DB.unlink()
os.environ["MPE_DB_PATH"] = str(TMP_DB)
os.environ["SEED_DEMO_DATA"] = "true"

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402
from app.config import settings  # noqa: E402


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
    r = client.get("/employee")
    tok = csrf_from(r.text)
    client.post("/logout", data={"csrf_token": tok}, follow_redirects=False)


def test_form_shows_all_ten_requirements():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        r = c.get("/proposals/PRP-DEMO0001/edit")
        assert r.status_code == 200
        for code in ["REQ-01", "REQ-05", "REQ-10"]:
            assert code in r.text, f"{code} missing from form"


def test_save_answers_persists_and_shows_status():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        data["ans_REQ-05"] = "N/A"
        r = c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        assert r.status_code == 303
        page = c.get("/proposals/PRP-DEMO0001/edit").text
        assert "Detailed test answer for REQ-01" in page
        assert "N/A reason pending" in page


def test_evidence_link_upload_and_delete():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-01", "link_url": "https://example.org/evidence"},
                   follow_redirects=False)
        assert r.status_code == 303
        page = c.get("/proposals/PRP-DEMO0001/edit").text
        assert "https://example.org/evidence" in page
        # upload a small text file
        tok = csrf_from(page)
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-02", "link_url": ""},
                   files={"file": ("note.txt", b"evidence content", "text/plain")},
                   follow_redirects=False)
        assert r.status_code == 303
        page = c.get("/proposals/PRP-DEMO0001/edit").text
        assert "note.txt" in page
        # delete the uploaded evidence via its delete form
        m = re.search(r"/proposals/PRP-DEMO0001/evidence/(\d+)/delete", page)
        assert m
        tok = csrf_from(page)
        r = c.post(f"/proposals/PRP-DEMO0001/evidence/{m.group(1)}/delete", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303


def test_other_employee_cannot_edit_or_upload():
    with TestClient(app) as c:
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        assert c.get("/proposals/PRP-DEMO0001/edit").status_code == 403
        tok = csrf_from(c.get("/employee").text)
        r = c.post("/proposals/PRP-DEMO0001/edit", data={"csrf_token": tok, "title": "hack"}, follow_redirects=False)
        assert r.status_code == 403
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-01", "link_url": "https://evil.example"},
                   follow_redirects=False)
        assert r.status_code == 403


def test_evidence_link_scheme_validation():
    with TestClient(app) as c:
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        # javascript: link rejected
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-01", "link_url": "javascript:alert(1)"},
                   follow_redirects=False)
        assert r.status_code == 400, f"javascript link should be 400, got {r.status_code}"
        # data: link rejected
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-01", "link_url": "data:text/html,<script>alert(1)</script>"},
                   follow_redirects=False)
        assert r.status_code == 400
        # https link accepted
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-01", "link_url": "https://example.org/evidence"},
                   follow_redirects=False)
        assert r.status_code == 303
        # blank link with a file still works
        r = c.post("/proposals/PRP-DEMO0001/evidence",
                   data={"csrf_token": tok, "req_code": "REQ-02", "link_url": ""},
                   files={"file": ("ok.txt", b"hello", "text/plain")},
                   follow_redirects=False)
        assert r.status_code == 303


def test_evidence_upload_size_limit():
    from app.config import settings as _s
    original = _s.MAX_UPLOAD_BYTES
    _s.MAX_UPLOAD_BYTES = 1024  # 1 KB for this test
    try:
        with TestClient(app) as c:
            login(c, "employee1@companya.example", "DemoEmp1!2026")
            tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
            big = b"x" * 2048  # 2 KB — over the 1 KB limit
            r = c.post("/proposals/PRP-DEMO0001/evidence",
                       data={"csrf_token": tok, "req_code": "REQ-01", "link_url": ""},
                       files={"file": ("big.txt", big, "text/plain")},
                       follow_redirects=False)
            assert r.status_code == 400, f"over-limit file should be 400, got {r.status_code}"
            # under the limit still works
            small = b"y" * 512
            r = c.post("/proposals/PRP-DEMO0001/evidence",
                       data={"csrf_token": tok, "req_code": "REQ-01", "link_url": ""},
                       files={"file": ("small.txt", small, "text/plain")},
                       follow_redirects=False)
            assert r.status_code == 303, f"under-limit file should be 303, got {r.status_code}"
    finally:
        _s.MAX_UPLOAD_BYTES = original

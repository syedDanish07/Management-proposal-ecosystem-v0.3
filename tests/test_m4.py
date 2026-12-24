"""Milestone 4 tests — admin users, routing, Knowledge Base management."""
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


def logout(client):
    for url in ("/employee", "/supervisor", "/admin", "/notifications"):
        r = client.get(url, follow_redirects=False)
        if r.status_code == 200 and "csrf_token" in r.text:
            tok = csrf_from(r.text)
            client.post("/logout", data={"csrf_token": tok}, follow_redirects=False)
            return


def test_admin_can_list_and_create_user_and_non_admin_blocked():
    with TestClient(app) as c:
        login(c, "admin@companya.example", "DemoAdmin!2026")
        r = c.get("/admin/users")
        assert r.status_code == 200
        tok = csrf_from(r.text)
        r = c.post("/admin/users", data={
            "csrf_token": tok, "email": "newuser@companya.example", "display_name": "New User",
            "department": "Operations", "role": "employee", "password": "NewUserPass!2026",
        }, follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        row = conn.execute("SELECT id FROM users WHERE email='newuser@companya.example'").fetchone()
        conn.close()
        assert row is not None
        logout(c)

        login(c, "employee1@companya.example", "DemoEmp1!2026")
        assert c.get("/admin/users").status_code == 403
        assert c.get("/admin/kb").status_code == 403


def test_routing_assigns_reviewer_on_submit():
    with TestClient(app) as c:
        # admin sets routing: Operations -> supervisor1
        login(c, "admin@companya.example", "DemoAdmin!2026")
        tok = csrf_from(c.get("/admin/routing").text)
        conn = get_db()
        sup = conn.execute("SELECT id FROM users WHERE email='supervisor1@companya.example'").fetchone()["id"]
        conn.close()
        r = c.post("/admin/routing", data={"csrf_token": tok, "department": "Operations", "reviewer_id": sup},
                   follow_redirects=False)
        assert r.status_code == 303
        logout(c)

        # employee submits -> assigned_reviewer_id set
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        data = {"csrf_token": tok, "title": "Demo: Office Supplies Process Review"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post("/proposals/PRP-DEMO0001/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get("/proposals/PRP-DEMO0001/edit").text)
        c.post("/proposals/PRP-DEMO0001/submit", data={"csrf_token": tok}, follow_redirects=False)
        conn = get_db()
        assigned = conn.execute("SELECT assigned_reviewer_id FROM proposals WHERE id='PRP-DEMO0001'").fetchone()["assigned_reviewer_id"]
        conn.close()
        assert assigned == sup


def test_kb_create_and_version_separate_from_skill_files():
    with TestClient(app) as c:
        login(c, "admin@companya.example", "DemoAdmin!2026")
        tok = csrf_from(c.get("/admin/kb").text)
        r = c.post("/admin/kb", data={
            "csrf_token": tok, "title": "Sample KB Policy", "provenance": "Training example",
            "content": "Policy text version one.",
        }, follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        doc = conn.execute("SELECT id FROM kb_documents WHERE title='Sample KB Policy'").fetchone()
        conn.close()
        assert doc is not None
        tok = csrf_from(c.get(f"/admin/kb/{doc['id']}").text)
        r = c.post(f"/admin/kb/{doc['id']}/version", data={
            "csrf_token": tok, "content": "Policy text version two.", "note": "Updated",
        }, follow_redirects=False)
        assert r.status_code == 303
        page = c.get(f"/admin/kb/{doc['id']}").text
        assert "Policy text version two." in page

        # skill files unchanged
        conn = get_db()
        rows = conn.execute("SELECT filename, sha256 FROM skill_files").fetchall()
        conn.close()
        assert len(rows) == 3
        for row in rows:
            assert sha256_file(settings.SKILL_FILES_DIR / row["filename"]) == row["sha256"]


def test_skill_file_version_add_activate_and_originals_unchanged():
    with TestClient(app) as c:
        login(c, "admin@companya.example", "DemoAdmin!2026")
        assert c.get("/admin/skill-files").status_code == 200
        tok = csrf_from(c.get("/admin/skill-files").text)
        r = c.post("/admin/skill-files/version", data={
            "csrf_token": tok,
            "filename": "management_proposal_v0_1.md",
            "version_label": "v0.2-test",
            "note": "test version",
            "content": "TEST ACTIVE VERSION CONTENT",
        }, follow_redirects=False)
        assert r.status_code == 303
        conn = get_db()
        vid = conn.execute("SELECT id FROM skill_file_versions WHERE version_label='v0.2-test'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get("/admin/skill-files").text)
        r = c.post(f"/admin/skill-files/version/{vid}/activate", data={"csrf_token": tok}, follow_redirects=False)
        assert r.status_code == 303
        # loader now returns active content for that filename
        from app.ai.skill_loader import load_skill_files
        conn = get_db()
        texts, _ = load_skill_files(conn)
        conn.close()
        assert texts["management_proposal_v0_1.md"] == "TEST ACTIVE VERSION CONTENT"
        # originals unchanged (hashes still match)
        conn = get_db()
        rows = conn.execute("SELECT filename, sha256 FROM skill_files").fetchall()
        conn.close()
        for row in rows:
            assert sha256_file(settings.SKILL_FILES_DIR / row["filename"]) == row["sha256"]
        # non-admin blocked
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        assert c.get("/admin/skill-files").status_code == 403


def test_admin_analytics_page_and_permissions():
    with TestClient(app) as c:
        login(c, "admin@companya.example", "DemoAdmin!2026")
        r = c.get("/admin/analytics")
        assert r.status_code == 200
        assert "Proposals by status" in r.text
        assert "AI gate health" in r.text
        logout(c)
        login(c, "employee1@companya.example", "DemoEmp1!2026")
        assert c.get("/admin/analytics").status_code == 403
        logout(c)
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        assert c.get("/admin/analytics").status_code == 403


def test_supervisor_queue_filtered_to_routed_or_unrouted():
    with TestClient(app) as c:
        # admin creates a second supervisor and routes Finance to them
        login(c, "admin@companya.example", "DemoAdmin!2026")
        tok = csrf_from(c.get("/admin/users").text)
        c.post("/admin/users", data={
            "csrf_token": tok, "email": "supervisor2@companya.example", "display_name": "Second Supervisor",
            "department": "Finance", "role": "supervisor", "password": "DemoSup2!2026",
        }, follow_redirects=False)
        conn = get_db()
        sup2 = conn.execute("SELECT id FROM users WHERE email='supervisor2@companya.example'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get("/admin/routing").text)
        c.post("/admin/routing", data={"csrf_token": tok, "department": "Finance", "reviewer_id": sup2}, follow_redirects=False)
        logout(c)

        # Employee 2 is in Finance -> create + submit a proposal -> routed to sup2
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        c.post("/employee/proposals", data={"title": "Finance Routed Proposal", "csrf_token": tok}, follow_redirects=False)
        page = c.get("/employee").text
        import re as _re
        m = _re.search(r"/proposals/(PRP-[A-Z0-9]+)\"", page)
        # find the finance proposal id via DB for reliability
        conn = get_db()
        pid = conn.execute("SELECT id FROM proposals WHERE title='Finance Routed Proposal'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        data = {"csrf_token": tok, "title": "Finance Routed Proposal"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        c.post(f"/proposals/{pid}/submit", data={"csrf_token": tok}, follow_redirects=False)
        logout(c)

        # supervisor1 should NOT see the Finance routed proposal in the queue
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        page = c.get("/supervisor").text
        assert pid not in page, "supervisor1 should not see Finance proposal routed to supervisor2"
        assert "Awaiting my review" in page
        logout(c)

        # supervisor2 SHOULD see it
        r = c.get("/login"); tok = csrf_from(r.text)
        c.post("/login", data={"email": "supervisor2@companya.example", "password": "DemoSup2!2026", "csrf_token": tok}, follow_redirects=False)
        page = c.get("/supervisor").text
        assert pid in page


def test_supervisor_review_page_respects_assignment():
    with TestClient(app) as c:
        # admin creates a second supervisor and routes Finance to them
        login(c, "admin@companya.example", "DemoAdmin!2026")
        tok = csrf_from(c.get("/admin/users").text)
        c.post("/admin/users", data={
            "csrf_token": tok, "email": "supervisor3@companya.example", "display_name": "Third Supervisor",
            "department": "Finance", "role": "supervisor", "password": "DemoSup3!2026",
        }, follow_redirects=False)
        conn = get_db()
        sup3 = conn.execute("SELECT id FROM users WHERE email='supervisor3@companya.example'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get("/admin/routing").text)
        c.post("/admin/routing", data={"csrf_token": tok, "department": "Finance", "reviewer_id": sup3}, follow_redirects=False)
        logout(c)

        # employee2 (Finance) creates + submits -> routed to supervisor3
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        c.post("/employee/proposals", data={"title": "Finance Routed Review Test", "csrf_token": tok}, follow_redirects=False)
        conn = get_db()
        pid = conn.execute("SELECT id FROM proposals WHERE title='Finance Routed Review Test'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        data = {"csrf_token": tok, "title": "Finance Routed Review Test"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Detailed test answer for REQ-{i:02d} covering problem, objective, resources and evidence clearly."
        c.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        c.post(f"/proposals/{pid}/submit", data={"csrf_token": tok}, follow_redirects=False)
        logout(c)

        # supervisor1 (not assigned) gets 403
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        r = c.get(f"/supervisor/proposals/{pid}")
        assert r.status_code == 403, f"other supervisor should be blocked, got {r.status_code}"
        logout(c)

        # supervisor3 (assigned) can open it
        r = c.get("/login"); tok = csrf_from(r.text)
        c.post("/login", data={"email": "supervisor3@companya.example", "password": "DemoSup3!2026", "csrf_token": tok}, follow_redirects=False)
        r = c.get(f"/supervisor/proposals/{pid}")
        assert r.status_code == 200, f"assigned supervisor should see it, got {r.status_code}"


def test_unassigned_supervisor_blocked_on_all_proposal_endpoints():
    with TestClient(app) as c:
        # admin creates supervisor2 and routes Finance to them
        login(c, "admin@companya.example", "DemoAdmin!2026")
        tok = csrf_from(c.get("/admin/users").text)
        c.post("/admin/users", data={
            "csrf_token": tok, "email": "supervisor4@companya.example", "display_name": "Fourth Supervisor",
            "department": "Finance", "role": "supervisor", "password": "DemoSup4!2026",
        }, follow_redirects=False)
        conn = get_db()
        sup4 = conn.execute("SELECT id FROM users WHERE email='supervisor4@companya.example'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get("/admin/routing").text)
        c.post("/admin/routing", data={"csrf_token": tok, "department": "Finance", "reviewer_id": sup4}, follow_redirects=False)
        logout(c)

        # employee2 (Finance) creates + submits -> routed to supervisor4
        login(c, "employee2@companya.example", "DemoEmp2!2026")
        tok = csrf_from(c.get("/employee").text)
        c.post("/employee/proposals", data={"title": "Finance Scope Test", "csrf_token": tok}, follow_redirects=False)
        conn = get_db()
        pid = conn.execute("SELECT id FROM proposals WHERE title='Finance Scope Test'").fetchone()["id"]
        conn.close()
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        data = {"csrf_token": tok, "title": "Finance Scope Test"}
        for i in range(1, 11):
            data[f"ans_REQ-{i:02d}"] = f"Answer {i:02d}"
        c.post(f"/proposals/{pid}/edit", data=data, follow_redirects=False)
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        c.post(f"/proposals/{pid}/submit", data={"csrf_token": tok}, follow_redirects=False)
        tok = csrf_from(c.get(f"/proposals/{pid}/edit").text)
        c.post(f"/proposals/{pid}/run-ai", data={"csrf_token": tok}, follow_redirects=False)
        logout(c)

        # supervisor1 (not assigned) is blocked on all four endpoints
        login(c, "supervisor1@companya.example", "DemoSup1!2026")
        assert c.get(f"/proposals/{pid}").status_code == 403
        assert c.get(f"/proposals/{pid}/document.pdf").status_code == 403
        assert c.get(f"/proposals/{pid}/document.docx").status_code == 403
        assert c.get(f"/proposals/{pid}/ai-result").status_code == 403
        logout(c)

        # supervisor4 (assigned) can open all four
        r = c.get("/login"); tok = csrf_from(r.text)
        c.post("/login", data={"email": "supervisor4@companya.example", "password": "DemoSup4!2026", "csrf_token": tok}, follow_redirects=False)
        assert c.get(f"/proposals/{pid}").status_code == 200
        assert c.get(f"/proposals/{pid}/document.pdf").status_code == 200
        assert c.get(f"/proposals/{pid}/document.docx").status_code == 200
        assert c.get(f"/proposals/{pid}/ai-result").status_code == 200

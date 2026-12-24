"""Company A — Management Proposal Ecosystem: FastAPI application."""
import secrets
import shutil
from pathlib import Path
from fastapi import FastAPI, Request, Form, HTTPException, UploadFile, File
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from app.config import settings
from app.database import init_db, get_db, utcnow
from app.security import (
    COOKIE, verify_password, make_session_cookie, read_session,
    get_current_user, require_role, check_csrf, hash_password,
)
from app.services.bootstrap import seed_all

app = FastAPI(title=settings.APP_NAME)
templates = Jinja2Templates(directory=str(settings.BASE_DIR / "app" / "templates"))
app.mount("/static", StaticFiles(directory=str(settings.BASE_DIR / "app" / "static")), name="static")


@app.on_event("startup")
def startup():
    conn = init_db()
    seed_all(conn)
    conn.close()


def audit(conn, actor_id, action, entity="", entity_id="", detail=""):
    conn.execute(
        "INSERT INTO audit_log (actor_id, action, entity, entity_id, detail, created_at) VALUES (?,?,?,?,?,?)",
        (actor_id, action, entity, entity_id, detail, utcnow()),
    )
    conn.commit()


def render(request, name, title, user=None, flash=None, csrf_token=None, **ctx):
    sess = read_session(request)
    token = csrf_token or (sess or {}).get("csrf", "")
    return templates.TemplateResponse(name, {
        "request": request, "title": title, "user": user,
        "flash": flash, "csrf_token": token, **ctx,
    })


@app.get("/health")
def health():
    return {"status": "ok", "version": settings.APP_VERSION}


@app.get("/")
def home(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    conn.close()
    if not user:
        return RedirectResponse("/login", status_code=303)
    target = {"employee": "/employee", "supervisor": "/supervisor", "admin": "/admin"}[user["role"]]
    return RedirectResponse(target, status_code=303)


@app.get("/login")
def login_page(request: Request):
    sess = read_session(request)
    csrf = (sess or {}).get("csrf")
    if not csrf:
        token, csrf = make_session_cookie(None)
        resp = render(request, "login.html", "Sign in", csrf_token=csrf)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.SESSION_HTTPS_ONLY, max_age=settings.SESSION_MAX_AGE_SECONDS)
        return resp
    return render(request, "login.html", "Sign in", csrf_token=csrf)


@app.post("/login")
def login_submit(request: Request, email: str = Form(...), password: str = Form(...), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    row = conn.execute("SELECT * FROM users WHERE lower(email)=lower(?) AND active=1", (email.strip(),)).fetchone()
    if not row or not verify_password(password, row["password_hash"]):
        conn.close()
        return render(request, "login.html", "Sign in", error="Invalid email or password", csrf_token=csrf_token)
    token, csrf = make_session_cookie(row["id"])
    audit(conn, row["id"], "LOGIN", "user", str(row["id"]))
    conn.close()
    target = {"employee": "/employee", "supervisor": "/supervisor", "admin": "/admin"}[row["role"]]
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.SESSION_HTTPS_ONLY, max_age=settings.SESSION_MAX_AGE_SECONDS)
    return resp


@app.post("/logout")
def logout(request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@app.get("/employee")
def employee_dashboard(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    proposals = [dict(r) for r in conn.execute("SELECT * FROM proposals WHERE owner_id=? AND status != 'Deleted' ORDER BY created_at DESC", (user["id"],)).fetchall()]
    conn.close()
    return render(request, "employee.html", "My Proposals", user=user, proposals=proposals)


@app.post("/employee/proposals")
def create_proposal(request: Request, title: str = Form(...), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    pid = "PRP-" + secrets.token_hex(4).upper()
    conn.execute(
        "INSERT INTO proposals (id, title, owner_id, department, status, created_at) VALUES (?,?,?,?,?,?)",
        (pid, title.strip(), user["id"], user["department"], "Draft", utcnow()),
    )
    audit(conn, user["id"], "CREATE_PROPOSAL", "proposal", pid, title.strip())
    conn.close()
    return RedirectResponse("/employee", status_code=303)




def _supervisor_blocked(user, p) -> bool:
    """True if a supervisor is not allowed to view this proposal (assigned to someone else)."""
    return (user["role"] == "supervisor"
            and p["assigned_reviewer_id"] is not None
            and p["assigned_reviewer_id"] != user["id"])


@app.get("/proposals/{proposal_id}")
def proposal_detail(proposal_id: str, request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    if not user:
        conn.close()
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    row = conn.execute(
        "SELECT p.*, u.display_name, u.email, r.display_name AS reviewer_name "
        "FROM proposals p JOIN users u ON u.id=p.owner_id "
        "LEFT JOIN users r ON r.id=p.assigned_reviewer_id WHERE p.id=?",
        (proposal_id,),
    ).fetchone()
    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Proposal not found")
    p = dict(row)
    if _supervisor_blocked(user, p):
        conn.close()
        raise HTTPException(status_code=403, detail="Forbidden: this proposal is assigned to another supervisor")
    if user["role"] == "employee" and p["owner_id"] != user["id"]:
        audit(conn, user["id"], "ACCESS_DENIED", "proposal", proposal_id, "Employee attempted to view another employee's proposal")
        conn.close()
        raise HTTPException(status_code=403, detail="Forbidden: you may only view your own proposals")
    reviews = [dict(r) for r in conn.execute(
        "SELECT rv.*, u.display_name AS reviewer_name FROM reviews rv JOIN users u ON u.id=rv.reviewer_id WHERE rv.proposal_id=? ORDER BY rv.created_at DESC",
        (proposal_id,),
    ).fetchall()]
    summary = ""
    if p["status"] == "Verified":
        from app.services.documents import _collect, verification_summary
        summary = verification_summary(_collect(conn, proposal_id))
    conn.close()
    return render(request, "proposal_detail.html", f"Proposal {proposal_id}", user=user, p=p, reviews=reviews, summary=summary)


@app.get("/supervisor")
def supervisor_dashboard(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["supervisor"])
    proposals = [dict(r) for r in conn.execute(
        "SELECT * FROM proposals WHERE status != 'Deleted' AND "
        "(assigned_reviewer_id = ? OR assigned_reviewer_id IS NULL) ORDER BY created_at DESC",
        (user["id"],),
    ).fetchall()]
    for pr in proposals:
        pr["gate_status"] = _latest_gate(conn, pr["id"]) or "Not run"
    reviews = [dict(r) for r in conn.execute("SELECT * FROM reviews ORDER BY created_at DESC LIMIT 20").fetchall()]

    awaiting = sum(1 for pr in proposals if pr["status"] == "Submitted")
    awaiting_revision = sum(1 for pr in proposals if pr["gate_status"] == "RETURNED FOR REVISION")
    my_decisions = conn.execute("SELECT COUNT(*) AS n FROM reviews WHERE reviewer_id=?", (user["id"],)).fetchone()["n"]
    last_row = conn.execute("SELECT MAX(created_at) AS d FROM reviews WHERE reviewer_id=?", (user["id"],)).fetchone()
    stats = {
        "awaiting": awaiting,
        "awaiting_revision": awaiting_revision,
        "my_decisions": my_decisions,
        "last_decision": last_row["d"] if last_row and last_row["d"] else "—",
    }
    conn.close()
    return render(request, "supervisor.html", "Review Queue", user=user, proposals=proposals, reviews=reviews, stats=stats)




def _latest_gate(conn, proposal_id):
    row = conn.execute(
        "SELECT gate_status FROM verification_reports WHERE proposal_id=? AND superseded=0 ORDER BY draft_version DESC, id DESC LIMIT 1",
        (proposal_id,),
    ).fetchone()
    return row["gate_status"] if row else None


@app.post("/supervisor/proposals/{proposal_id}/decision")
def supervisor_decision(proposal_id: str, request: Request, decision: str = Form(...), comments: str = Form(""), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["supervisor"])
    allowed = {"Verified — Ready for Delivery", "Needs Revision", "Insufficient Supporting Evidence"}
    if decision not in allowed:
        conn.close()
        return RedirectResponse(f"/supervisor/proposals/{proposal_id}?error=invalid_decision", status_code=303)
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close()
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p["status"] != "Submitted":
        conn.close()
        return RedirectResponse(f"/supervisor/proposals/{proposal_id}?error=not_submitted", status_code=303)
    gate = _latest_gate(conn, proposal_id)
    if gate == "RETURNED FOR REVISION":
        conn.close()
        return RedirectResponse(f"/supervisor/proposals/{proposal_id}?error=awaiting_revision", status_code=303)
    if gate != "FORMATTED FOR HUMAN VERIFICATION":
        conn.close()
        return RedirectResponse(f"/supervisor/proposals/{proposal_id}?error=gate_not_passed", status_code=303)
    if p["assigned_reviewer_id"] is not None and p["assigned_reviewer_id"] != user["id"]:
        conn.close()
        return RedirectResponse(f"/supervisor/proposals/{proposal_id}?error=not_assigned", status_code=303)
    conn.execute(
        "INSERT INTO reviews (proposal_id, reviewer_id, decision, comments, created_at) VALUES (?,?,?,?,?)",
        (proposal_id, user["id"], decision, comments.strip(), utcnow()),
    )
    new_status = "Verified" if decision.startswith("Verified") else ("Needs Revision" if decision == "Needs Revision" else "Clarification Required")
    conn.execute("UPDATE proposals SET status=? WHERE id=?", (new_status, proposal_id))
    if not decision.startswith("Verified"):
        conn.execute(
            "UPDATE verification_reports SET superseded=1 WHERE proposal_id=? AND superseded=0",
            (proposal_id,),
        )
    notify(conn, p["owner_id"], proposal_id, "DECISION", f"Decision on {proposal_id}: {decision}. {comments.strip()}")
    if decision.startswith("Verified"):
        from app.services.documents import _collect, to_pdf, to_docx
        conn.commit()
        data_obj = _collect(conn, proposal_id)
        sdir = _snapshot_dir()
        import secrets as _secrets
        token = _secrets.token_hex(6)
        pdf_name = f"{proposal_id}_{token}.pdf"
        docx_name = f"{proposal_id}_{token}.docx"
        (sdir / pdf_name).write_bytes(to_pdf(data_obj))
        (sdir / docx_name).write_bytes(to_docx(data_obj))
        rev_id = conn.execute("SELECT id FROM reviews WHERE proposal_id=? ORDER BY id DESC LIMIT 1", (proposal_id,)).fetchone()["id"]
        conn.execute("INSERT INTO document_snapshots (proposal_id, review_id, pdf_path, docx_path, created_at) VALUES (?,?,?,?,?)",
                     (proposal_id, rev_id, pdf_name, docx_name, utcnow()))
    audit(conn, user["id"], "REVIEW_DECISION", "proposal", proposal_id, decision)
    conn.commit()
    conn.close()
    code = "verified" if decision.startswith("Verified") else ("revision" if decision == "Needs Revision" else "clarification")
    return RedirectResponse(f"/supervisor/proposals/{proposal_id}?recorded={code}", status_code=303)


@app.get("/admin")
def admin_dashboard(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY id").fetchall()]
    skill_files = [dict(r) for r in conn.execute("SELECT * FROM skill_files ORDER BY filename").fetchall()]
    notes = [dict(r) for r in conn.execute("SELECT * FROM methodology_notes").fetchall()]
    audit_rows = [dict(r) for r in conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT 25").fetchall()]
    conn.close()
    return render(request, "admin.html", "Admin", user=user, users=users, skill_files=skill_files, notes=notes, audit=audit_rows)

@app.post("/employee/proposals/{proposal_id}/delete")
def delete_proposal(proposal_id: str, request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close()
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p["owner_id"] != user["id"]:
        audit(conn, user["id"], "DELETE_DENIED", "proposal", proposal_id, "Employee attempted to delete another employee's proposal")
        conn.close()
        raise HTTPException(status_code=403, detail="Forbidden: you may only delete your own proposals")
    if p["status"] == "Verified":
        conn.close(); raise HTTPException(status_code=409, detail="Proposal is Verified and locked; it cannot be deleted")
    conn.execute("UPDATE proposals SET status='Deleted' WHERE id=?", (proposal_id,))
    audit(conn, user["id"], "DELETE_PROPOSAL", "proposal", proposal_id, f"Soft-deleted (was: {p['status']}) — {p['title']}")
    conn.close()
    return RedirectResponse("/employee", status_code=303)

def _status_for(conn, proposal_id, req_code, req_type, answer):
    has_answer = bool(answer and answer.strip())
    is_na = has_answer and answer.strip().upper() == "N/A"
    ev_count = conn.execute(
        "SELECT COUNT(*) AS n FROM evidence WHERE proposal_id=? AND req_code=?",
        (proposal_id, req_code),
    ).fetchone()["n"]
    if not has_answer:
        return "Pending"
    if is_na:
        if req_type == "Conditional":
            return "N/A for review" if ev_count > 0 else "N/A reason pending"
        return "Input required"
    if ev_count == 0:
        return "Evidence Pending"
    return "Ready for Review"


def _load_form(conn, proposal_id):
    reqs = [dict(r) for r in conn.execute("SELECT * FROM requirement_definitions ORDER BY code").fetchall()]
    answers = {r["req_code"]: r["answer"] for r in conn.execute(
        "SELECT req_code, answer FROM proposal_answers WHERE proposal_id=?", (proposal_id,)
    ).fetchall()}
    evidence = [dict(r) for r in conn.execute(
        "SELECT * FROM evidence WHERE proposal_id=? ORDER BY req_code, id", (proposal_id,)
    ).fetchall()]
    rows = []
    for r in reqs:
        ans = answers.get(r["code"], "")
        rows.append({
            "code": r["code"], "framework": r["framework"], "question": r["question"],
            "requirement_type": r["requirement_type"], "answer": ans,
            "status": _status_for(conn, proposal_id, r["code"], r["requirement_type"], ans),
            "evidence": [e for e in evidence if e["req_code"] == r["code"]],
        })
    return rows


@app.get("/proposals/{proposal_id}/edit")
def edit_proposal(proposal_id: str, request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close(); raise HTTPException(status_code=404, detail="Proposal not found")
    if p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden: not your proposal")
    rows = _load_form(conn, proposal_id)
    conn.close()
    return render(request, "proposal_form.html", f"Edit {proposal_id}", user=user, p=dict(p), rows=rows)


@app.post("/proposals/{proposal_id}/edit")
async def save_proposal(proposal_id: str, request: Request):
    form = await request.form()
    csrf_token = form.get("csrf_token", "")
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p or p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if p["status"] in ("Submitted", "Verified"):
        conn.close(); raise HTTPException(status_code=409, detail="Proposal is locked while under review or after verification")
    title = str(form.get("title", "")).strip() or p["title"]
    conn.execute("UPDATE proposals SET title=? WHERE id=?", (title, proposal_id))
    reqs = [r["code"] for r in conn.execute("SELECT code FROM requirement_definitions").fetchall()]
    for code in reqs:
        ans = str(form.get(f"ans_{code}", "")).strip()
        conn.execute(
            "INSERT INTO proposal_answers (proposal_id, req_code, answer, updated_at) VALUES (?,?,?,?) "
            "ON CONFLICT(proposal_id, req_code) DO UPDATE SET answer=excluded.answer, updated_at=excluded.updated_at",
            (proposal_id, code, ans, utcnow()),
        )
    audit(conn, user["id"], "SAVE_PROPOSAL", "proposal", proposal_id, "answers saved")
    conn.close()
    return RedirectResponse(f"/proposals/{proposal_id}/edit?saved=1", status_code=303)


ALLOWED_EXT = {".pdf", ".docx", ".xlsx", ".xls", ".png", ".jpg", ".jpeg", ".txt", ".csv"}




def _safe_link(url: str) -> str | None:
    """Return the url only if it is http/https, otherwise None."""
    u = (url or "").strip()
    if not u:
        return ""
    low = u.lower()
    if low.startswith("http://") or low.startswith("https://"):
        return u
    return None


@app.post("/proposals/{proposal_id}/evidence")
async def add_evidence(proposal_id: str, request: Request):
    form = await request.form()
    check_csrf(request, form.get("csrf_token", ""))
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p or p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if p["status"] not in ("Draft", "Needs Revision", "Clarification Required"):
        conn.close(); raise HTTPException(status_code=409, detail="Evidence is locked while the proposal is under review or verified")
    req_code = str(form.get("req_code", "")).strip()
    raw_link = str(form.get("link_url", "")).strip()
    link_url = _safe_link(raw_link)
    if link_url is None:
        conn.close()
        raise HTTPException(status_code=400, detail="Evidence link must start with http:// or https://")
    upload = form.get("file")
    now = utcnow()
    if link_url:
        conn.execute(
            "INSERT INTO evidence (proposal_id, req_code, kind, label, link_url, uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?)",
            (proposal_id, req_code, "link", link_url, link_url, user["id"], now),
        )
    if upload is not None and getattr(upload, "filename", ""):
        original = Path(upload.filename).name
        ext = Path(original).suffix.lower()
        if ext not in ALLOWED_EXT:
            conn.close(); raise HTTPException(status_code=400, detail=f"File type not allowed: {ext}")
        settings.PRIVATE_UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        upload.file.seek(0)
        data = upload.file.read()
        if len(data) > settings.MAX_UPLOAD_BYTES:
            conn.close()
            raise HTTPException(status_code=400, detail=f"File too large: max {settings.MAX_UPLOAD_BYTES // (1024*1024)} MB")
        stored = f"{proposal_id}_{secrets.token_hex(6)}{ext}"
        dest = settings.PRIVATE_UPLOADS_DIR / stored
        with dest.open("wb") as fh:
            fh.write(data)
        conn.execute(
            "INSERT INTO evidence (proposal_id, req_code, kind, label, original_name, stored_name, uploaded_by, uploaded_at) VALUES (?,?,?,?,?,?,?,?)",
            (proposal_id, req_code, "file", original, original, stored, user["id"], now),
        )
    audit(conn, user["id"], "ADD_EVIDENCE", "proposal", proposal_id, req_code)
    conn.close()
    return RedirectResponse(f"/proposals/{proposal_id}/edit?saved=1", status_code=303)


@app.post("/proposals/{proposal_id}/evidence/{eid}/delete")
def delete_evidence(proposal_id: str, eid: int, request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p or p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if p["status"] not in ("Draft", "Needs Revision", "Clarification Required"):
        conn.close(); raise HTTPException(status_code=409, detail="Evidence is locked while the proposal is under review or verified")
    ev = conn.execute("SELECT * FROM evidence WHERE id=? AND proposal_id=?", (eid, proposal_id)).fetchone()
    if ev and ev["stored_name"]:
        f = settings.PRIVATE_UPLOADS_DIR / ev["stored_name"]
        if f.exists():
            f.unlink()
    conn.execute("DELETE FROM evidence WHERE id=? AND proposal_id=?", (eid, proposal_id))
    audit(conn, user["id"], "DELETE_EVIDENCE", "proposal", proposal_id, str(eid))
    conn.close()
    return RedirectResponse(f"/proposals/{proposal_id}/edit?saved=1", status_code=303)

def notify(conn, user_id, proposal_id, kind, message):
    conn.execute(
        "INSERT INTO notifications (user_id, proposal_id, kind, message, is_read, created_at) VALUES (?,?,?,?,0,?)",
        (user_id, proposal_id, kind, message, utcnow()),
    )


def _validate_for_submit(conn, proposal_id):
    reqs = [dict(r) for r in conn.execute("SELECT * FROM requirement_definitions ORDER BY code").fetchall()]
    answers = {r["req_code"]: r["answer"] for r in conn.execute(
        "SELECT req_code, answer FROM proposal_answers WHERE proposal_id=?", (proposal_id,)
    ).fetchall()}
    ev = {r["req_code"]: r["n"] for r in conn.execute(
        "SELECT req_code, COUNT(*) AS n FROM evidence WHERE proposal_id=? GROUP BY req_code", (proposal_id,)
    ).fetchall()}
    missing_mandatory = []
    warnings = []
    for r in reqs:
        code = r["code"]
        ans = (answers.get(code) or "").strip()
        if r["requirement_type"] == "Mandatory" and not ans:
            missing_mandatory.append(code)
        elif ans and ans.upper() != "N/A" and ev.get(code, 0) == 0:
            warnings.append(code)
    return missing_mandatory, warnings


@app.post("/proposals/{proposal_id}/submit")
def submit_proposal(proposal_id: str, request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p or p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if p["status"] not in ("Draft", "Needs Revision", "Clarification Required"):
        conn.close(); raise HTTPException(status_code=409, detail="Proposal is not in an editable state")
    missing, warnings = _validate_for_submit(conn, proposal_id)
    if missing:
        conn.close()
        return RedirectResponse(f"/proposals/{proposal_id}/edit?error=missing&codes={','.join(missing)}", status_code=303)
    conn.execute("UPDATE verification_reports SET superseded=1 WHERE proposal_id=?", (proposal_id,))
    conn.execute("UPDATE proposals SET status='Submitted', submitted_at=? WHERE id=?", (utcnow(), proposal_id))
    routed = conn.execute(
        "SELECT reviewer_id FROM reviewer_routing WHERE department=?", (p["department"],)
    ).fetchone()
    if routed:
        conn.execute("UPDATE proposals SET assigned_reviewer_id=? WHERE id=?", (routed["reviewer_id"], proposal_id))
        notify(conn, routed["reviewer_id"], proposal_id, "SUBMITTED",
               f"Proposal {proposal_id} ({p['title']}) submitted for review (routed to you for {p['department']}).")
    else:
        reviewers = conn.execute("SELECT id FROM users WHERE role='supervisor' AND active=1").fetchall()
        for rv in reviewers:
            notify(conn, rv["id"], proposal_id, "SUBMITTED", f"Proposal {proposal_id} ({p['title']}) submitted for review.")
    audit(conn, user["id"], "SUBMIT_PROPOSAL", "proposal", proposal_id, "warnings: " + (",".join(warnings) if warnings else "none"))
    conn.close()
    return RedirectResponse("/employee", status_code=303)


@app.get("/notifications")
def notifications_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    if not user:
        conn.close()
        return RedirectResponse("/login", status_code=303)
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (user["id"],)
    ).fetchall()]
    conn.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (user["id"],))
    conn.commit()
    conn.close()
    return render(request, "notifications.html", "Notifications", user=user, rows=rows)

@app.get("/supervisor/proposals/{proposal_id}")
def supervisor_review_page(proposal_id: str, request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["supervisor"])
    p = conn.execute(
        "SELECT p.*, u.display_name, u.email, u.department AS owner_dept "
        "FROM proposals p JOIN users u ON u.id=p.owner_id WHERE p.id=?",
        (proposal_id,),
    ).fetchone()
    if not p:
        conn.close(); raise HTTPException(status_code=404, detail="Proposal not found")
    if p["assigned_reviewer_id"] is not None and p["assigned_reviewer_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden: this proposal is assigned to another supervisor")
    rows = _load_form(conn, proposal_id)
    gate_status = _latest_gate(conn, proposal_id) or "Not run"
    reviews = [dict(r) for r in conn.execute(
        "SELECT rv.*, u.display_name AS reviewer_name FROM reviews rv JOIN users u ON u.id=rv.reviewer_id "
        "WHERE rv.proposal_id=? ORDER BY rv.created_at DESC",
        (proposal_id,),
    ).fetchall()]
    conn.close()
    can_decide = (p["status"] == "Submitted" and gate_status == "FORMATTED FOR HUMAN VERIFICATION")
    recorded = request.query_params.get("recorded")
    error = request.query_params.get("error")
    return render(request, "supervisor_review.html", f"Review {proposal_id}", user=user, p=dict(p), rows=rows, reviews=reviews, gate_status=gate_status, can_decide=can_decide, recorded=recorded, error=error)

@app.post("/proposals/{proposal_id}/run-ai")
def run_ai_processing(proposal_id: str, request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p or p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if p["status"] != "Submitted":
        conn.close(); raise HTTPException(status_code=409, detail="Run AI processing only on a Submitted proposal")
    missing, _ = _validate_for_submit(conn, proposal_id)
    if missing:
        conn.close()
        return RedirectResponse(f"/proposals/{proposal_id}/edit?error=missing&codes={','.join(missing)}", status_code=303)
    from app.ai.orchestrator import run_pipeline
    result = run_pipeline(conn, proposal_id)
    if result["gate_status"] == "RETURNED FOR REVISION":
        conn.execute("UPDATE proposals SET status='Needs Revision' WHERE id=?", (proposal_id,))
        conn.commit()
    audit(conn, user["id"], "RUN_AI", "proposal", proposal_id, f"SIMULATED gate={result['gate_status']} v{result['version']}")
    conn.close()
    return RedirectResponse(f"/proposals/{proposal_id}/ai-result", status_code=303)


@app.get("/proposals/{proposal_id}/ai-result")
def ai_result_page(proposal_id: str, request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    if not user:
        conn.close(); return RedirectResponse("/login", status_code=303)
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close(); raise HTTPException(status_code=404, detail="Proposal not found")
    if user["role"] == "employee" and p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if _supervisor_blocked(user, dict(p)):
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden: this proposal is assigned to another supervisor")
    drafts = [dict(r) for r in conn.execute("SELECT * FROM draft_versions WHERE proposal_id=? ORDER BY version DESC", (proposal_id,)).fetchall()]
    latest = drafts[0]["version"] if drafts else 0
    findings = [dict(r) for r in conn.execute("SELECT * FROM critique_findings WHERE proposal_id=? AND draft_version=? ORDER BY id", (proposal_id, latest)).fetchall()]
    report = conn.execute("SELECT * FROM verification_reports WHERE proposal_id=? AND draft_version=?", (proposal_id, latest)).fetchone()
    conn.close()
    import json
    checklist = json.loads(report["checklist_json"]) if report and report["checklist_json"] else {}
    directives = json.loads(report["directives_json"]) if report and report["directives_json"] else []
    from app.services.markdown import render_markdown
    draft_html = render_markdown(drafts[0]["content"]) if drafts else ""
    maj = sum(1 for f in findings if f["severity"] == "MAJ")
    minr = sum(1 for f in findings if f["severity"] == "MIN")
    has_result = bool(drafts)
    summary = ""
    if p["status"] == "Verified":
        from app.services.documents import _collect, verification_summary
        summary = verification_summary(_collect(conn, proposal_id))
    conn2 = get_db()
    conn2.close()
    return render(request, "ai_result.html", f"AI result {proposal_id}", user=user, p=dict(p),
                  drafts=drafts, latest=latest, findings=findings,
                  report=dict(report) if report else None, checklist=checklist, directives=directives,
                  draft_html=draft_html, maj=maj, minr=minr, has_result=has_result, summary=summary)

@app.get("/admin/users")
def admin_users_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    users = [dict(r) for r in conn.execute("SELECT * FROM users ORDER BY id").fetchall()]
    conn.close()
    return render(request, "admin_users.html", "Users", user=user, users=users)


@app.post("/admin/users")
def admin_create_user(request: Request, email: str = Form(...), display_name: str = Form(...),
                      department: str = Form(...), role: str = Form(...), password: str = Form(...),
                      csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    if role not in ("employee", "supervisor", "admin"):
        conn.close(); raise HTTPException(status_code=400, detail="Invalid role")
    try:
        conn.execute(
            "INSERT INTO users (email, display_name, department, role, password_hash) VALUES (?,?,?,?,?)",
            (email.strip().lower(), display_name.strip(), department.strip(), role, hash_password(password)),
        )
    except Exception as e:
        conn.close(); raise HTTPException(status_code=400, detail=f"Could not create user: {e}")
    audit(conn, user["id"], "CREATE_USER", "user", email.strip().lower())
    conn.commit(); conn.close()
    return RedirectResponse("/admin/users", status_code=303)


@app.post("/admin/users/{uid}/toggle")
def admin_toggle_user(uid: int, request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    row = conn.execute("SELECT active FROM users WHERE id=?", (uid,)).fetchone()
    if not row:
        conn.close(); raise HTTPException(status_code=404, detail="User not found")
    new = 0 if row["active"] else 1
    conn.execute("UPDATE users SET active=? WHERE id=?", (new, uid))
    audit(conn, user["id"], "TOGGLE_USER", "user", str(uid), f"active={new}")
    conn.commit(); conn.close()
    return RedirectResponse("/admin/users", status_code=303)


@app.get("/admin/routing")
def admin_routing_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    routes = [dict(r) for r in conn.execute(
        "SELECT rr.*, u.display_name FROM reviewer_routing rr JOIN users u ON u.id=rr.reviewer_id ORDER BY rr.department"
    ).fetchall()]
    supervisors = [dict(r) for r in conn.execute("SELECT id, display_name, department FROM users WHERE role='supervisor' AND active=1 ORDER BY display_name").fetchall()]
    conn.close()
    return render(request, "admin_routing.html", "Reviewer routing", user=user, routes=routes, supervisors=supervisors)


@app.post("/admin/routing")
def admin_set_routing(request: Request, department: str = Form(...), reviewer_id: int = Form(...), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    conn.execute(
        "INSERT INTO reviewer_routing (department, reviewer_id, updated_at) VALUES (?,?,?) "
        "ON CONFLICT(department) DO UPDATE SET reviewer_id=excluded.reviewer_id, updated_at=excluded.updated_at",
        (department.strip(), reviewer_id, utcnow()),
    )
    audit(conn, user["id"], "SET_ROUTING", "routing", department.strip(), f"reviewer_id={reviewer_id}")
    conn.commit(); conn.close()
    return RedirectResponse("/admin/routing", status_code=303)

@app.get("/admin/kb")
def admin_kb_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    docs = [dict(r) for r in conn.execute(
        "SELECT d.*, (SELECT COUNT(*) FROM kb_versions v WHERE v.document_id=d.id) AS version_count, "
        "(SELECT MAX(version) FROM kb_versions v WHERE v.document_id=d.id) AS latest_version "
        "FROM kb_documents d ORDER BY d.id DESC"
    ).fetchall()]
    conn.close()
    return render(request, "admin_kb.html", "Knowledge Base", user=user, docs=docs)


@app.post("/admin/kb")
def admin_kb_create(request: Request, title: str = Form(...), provenance: str = Form(""),
                    content: str = Form(...), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    cur = conn.execute("INSERT INTO kb_documents (title, provenance, created_at) VALUES (?,?,?)",
                       (title.strip(), provenance.strip(), utcnow()))
    doc_id = cur.lastrowid
    conn.execute("INSERT INTO kb_versions (document_id, version, content, note, created_at) VALUES (?,?,?,?,?)",
                 (doc_id, 1, content, "initial version", utcnow()))
    audit(conn, user["id"], "CREATE_KB_DOC", "kb_document", str(doc_id), title.strip())
    conn.commit(); conn.close()
    return RedirectResponse("/admin/kb", status_code=303)


@app.post("/admin/kb/{doc_id}/version")
def admin_kb_add_version(doc_id: int, request: Request, content: str = Form(...), note: str = Form(""),
                         csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    doc = conn.execute("SELECT * FROM kb_documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        conn.close(); raise HTTPException(status_code=404, detail="Document not found")
    next_v = conn.execute("SELECT COALESCE(MAX(version),0)+1 AS v FROM kb_versions WHERE document_id=?", (doc_id,)).fetchone()["v"]
    conn.execute("INSERT INTO kb_versions (document_id, version, content, note, created_at) VALUES (?,?,?,?,?)",
                 (doc_id, next_v, content, note.strip(), utcnow()))
    audit(conn, user["id"], "ADD_KB_VERSION", "kb_document", str(doc_id), f"v{next_v}")
    conn.commit(); conn.close()
    return RedirectResponse(f"/admin/kb/{doc_id}", status_code=303)


@app.get("/admin/kb/{doc_id}")
def admin_kb_view(doc_id: int, request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    doc = conn.execute("SELECT * FROM kb_documents WHERE id=?", (doc_id,)).fetchone()
    if not doc:
        conn.close(); raise HTTPException(status_code=404, detail="Document not found")
    versions = [dict(r) for r in conn.execute("SELECT * FROM kb_versions WHERE document_id=? ORDER BY version DESC", (doc_id,)).fetchall()]
    conn.close()
    return render(request, "admin_kb_view.html", f"KB {doc_id}", user=user, doc=dict(doc), versions=versions)

@app.get("/admin/skill-files")
def admin_skill_files_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    originals = [dict(r) for r in conn.execute("SELECT * FROM skill_files ORDER BY filename").fetchall()]
    versions = [dict(r) for r in conn.execute(
        "SELECT v.*, u.display_name AS created_by_name FROM skill_file_versions v "
        "LEFT JOIN users u ON u.id=v.created_by ORDER BY v.filename, v.id DESC"
    ).fetchall()]
    conn.close()
    return render(request, "admin_skill_files.html", "Skill Files", user=user, originals=originals, versions=versions)


@app.post("/admin/skill-files/version")
def admin_skill_file_add_version(request: Request, filename: str = Form(...), version_label: str = Form(...),
                                 content: str = Form(...), note: str = Form(""), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    conn.execute(
        "INSERT INTO skill_file_versions (filename, version_label, content, note, created_by, created_at) VALUES (?,?,?,?,?,?)",
        (filename.strip(), version_label.strip(), content, note.strip(), user["id"], utcnow()),
    )
    audit(conn, user["id"], "ADD_SKILL_VERSION", "skill_file", filename.strip(), version_label.strip())
    conn.commit(); conn.close()
    return RedirectResponse("/admin/skill-files", status_code=303)


@app.post("/admin/skill-files/version/{vid}/activate")
def admin_skill_file_activate(vid: int, request: Request, csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])
    row = conn.execute("SELECT * FROM skill_file_versions WHERE id=?", (vid,)).fetchone()
    if not row:
        conn.close(); raise HTTPException(status_code=404, detail="Version not found")
    conn.execute("UPDATE skill_file_versions SET is_active=0 WHERE filename=?", (row["filename"],))
    conn.execute("UPDATE skill_file_versions SET is_active=1 WHERE id=?", (vid,))
    audit(conn, user["id"], "ACTIVATE_SKILL_VERSION", "skill_file", row["filename"], row["version_label"])
    conn.commit(); conn.close()
    return RedirectResponse("/admin/skill-files", status_code=303)

def _snapshot_dir():
    d = settings.PRIVATE_UPLOADS_DIR / "snapshots"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _latest_snapshot(conn, proposal_id):
    return conn.execute(
        "SELECT * FROM document_snapshots WHERE proposal_id=? ORDER BY id DESC LIMIT 1", (proposal_id,)
    ).fetchone()


def _serve_doc(proposal_id, request, fmt):
    from app.services.documents import _collect, to_pdf, to_docx
    conn = get_db()
    user = get_current_user(request, conn)
    if not user:
        conn.close(); return RedirectResponse("/login", status_code=303)
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close(); raise HTTPException(status_code=404, detail="Proposal not found")
    if user["role"] == "employee" and p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if _supervisor_blocked(user, dict(p)):
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden: this proposal is assigned to another supervisor")
    snap = _latest_snapshot(conn, proposal_id) if p["status"] == "Verified" else None
    if snap:
        path = settings.PRIVATE_UPLOADS_DIR / "snapshots" / (snap["pdf_path"] if fmt == "pdf" else snap["docx_path"])
        conn.close()
        if not path.exists():
            raise HTTPException(status_code=404, detail="Snapshot file missing")
        data = path.read_bytes()
    else:
        data_obj = _collect(conn, proposal_id)
        conn.close()
        data = to_pdf(data_obj) if fmt == "pdf" else to_docx(data_obj)
    if fmt == "pdf":
        return Response(content=data, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{proposal_id}.pdf"'})
    return Response(content=data,
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{proposal_id}.docx"'})


@app.get("/proposals/{proposal_id}/document.pdf")
def proposal_pdf(proposal_id: str, request: Request):
    return _serve_doc(proposal_id, request, "pdf")


@app.get("/proposals/{proposal_id}/document.docx")
def proposal_docx(proposal_id: str, request: Request):
    return _serve_doc(proposal_id, request, "docx")

@app.get("/admin/analytics")
def admin_analytics_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["admin"])

    by_status = [dict(r) for r in conn.execute(
        "SELECT status, COUNT(*) AS n FROM proposals GROUP BY status ORDER BY n DESC").fetchall()]
    by_dept = [dict(r) for r in conn.execute(
        "SELECT department, COUNT(*) AS n FROM proposals GROUP BY department ORDER BY n DESC").fetchall()]

    gate_rows = [dict(r) for r in conn.execute(
        "SELECT p.id, (SELECT gate_status FROM verification_reports v WHERE v.proposal_id=p.id "
        "ORDER BY draft_version DESC, id DESC LIMIT 1) AS g FROM proposals p WHERE p.status != 'Deleted'"
    ).fetchall()]
    gate_health = {"FORMATTED FOR HUMAN VERIFICATION": 0, "RETURNED FOR REVISION": 0, "Not run": 0}
    for r in gate_rows:
        key = r["g"] or "Not run"
        gate_health[key] = gate_health.get(key, 0) + 1

    users_by_role = [dict(r) for r in conn.execute(
        "SELECT role, COUNT(*) AS n, SUM(active) AS active FROM users GROUP BY role ORDER BY role").fetchall()]

    seven_days_ago = utcnow()[:10]
    recent = {
        "created": conn.execute("SELECT COUNT(*) AS n FROM proposals WHERE substr(created_at,1,10) >= date('now','-7 day')").fetchone()["n"],
        "submitted": conn.execute("SELECT COUNT(*) AS n FROM proposals WHERE submitted_at IS NOT NULL AND substr(submitted_at,1,10) >= date('now','-7 day')").fetchone()["n"],
        "decided": conn.execute("SELECT COUNT(*) AS n FROM reviews WHERE substr(created_at,1,10) >= date('now','-7 day')").fetchone()["n"],
    }

    kb_docs = conn.execute("SELECT COUNT(*) AS n FROM kb_documents").fetchone()["n"]
    kb_versions = conn.execute("SELECT COUNT(*) AS n FROM kb_versions").fetchone()["n"]
    skill_versions = conn.execute("SELECT COUNT(*) AS n FROM skill_file_versions").fetchone()["n"]
    skill_active = conn.execute("SELECT COUNT(*) AS n FROM skill_file_versions WHERE is_active=1").fetchone()["n"]

    conn.close()
    return render(request, "admin_analytics.html", "Analytics", user=user,
                  by_status=by_status, by_dept=by_dept, gate_health=gate_health,
                  users_by_role=users_by_role, recent=recent,
                  kb_docs=kb_docs, kb_versions=kb_versions,
                  skill_versions=skill_versions, skill_active=skill_active)

@app.get("/api/notifications/unread-count")
def api_notifications_unread_count(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    if not user:
        conn.close()
        return {"count": 0}
    n = conn.execute(
        "SELECT COUNT(*) AS n FROM notifications WHERE user_id=? AND is_read=0", (user["id"],)
    ).fetchone()["n"]
    conn.close()
    return {"count": n}

@app.get("/help")
def help_page(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    conn.close()
    return render(request, "help.html", "Help", user=user)

@app.get("/proposals/{proposal_id}/evidence/{eid}")
def download_evidence(proposal_id: str, eid: int, request: Request):
    from fastapi.responses import FileResponse
    conn = get_db()
    user = get_current_user(request, conn)
    if not user:
        conn.close(); return RedirectResponse("/login", status_code=303)
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close(); raise HTTPException(status_code=404, detail="Proposal not found")
    # permissions: owner, admin, or supervisor (routed or unrouted)
    if user["role"] == "employee" and p["owner_id"] != user["id"]:
        conn.close(); raise HTTPException(status_code=403, detail="Forbidden")
    if user["role"] == "supervisor":
        if p["assigned_reviewer_id"] is not None and p["assigned_reviewer_id"] != user["id"]:
            conn.close(); raise HTTPException(status_code=403, detail="Forbidden: assigned to another supervisor")
    ev = conn.execute("SELECT * FROM evidence WHERE id=? AND proposal_id=?", (eid, proposal_id)).fetchone()
    conn.close()
    if not ev or not ev["stored_name"]:
        raise HTTPException(status_code=404, detail="Evidence file not found")
    path = settings.PRIVATE_UPLOADS_DIR / ev["stored_name"]
    if not path.exists():
        raise HTTPException(status_code=404, detail="File missing on disk")
    return FileResponse(str(path), filename=ev["original_name"] or ev["stored_name"])

@app.get("/employee/proposals/{proposal_id}/delete")
def delete_proposal_page(proposal_id: str, request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["employee"])
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    conn.close()
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Forbidden: not your proposal")
    if p["status"] == "Verified":
        return render(request, "delete_blocked.html", "Cannot delete", user=user, p=dict(p),
                      reason="This proposal is Verified and locked. Verified proposals cannot be deleted.")
    if p["status"] == "Submitted":
        return render(request, "delete_blocked.html", "Cannot delete", user=user, p=dict(p),
                      reason="This proposal is under review. Wait for a decision, or ask your supervisor to return it for revision.")
    return render(request, "delete_blocked.html", "Delete proposal", user=user, p=dict(p),
                  reason="To delete this proposal, use the Delete option from the ⋮ menu on My Proposals.")

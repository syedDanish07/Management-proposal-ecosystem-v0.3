"""Company A — Management Proposal Ecosystem: FastAPI application."""
import secrets
from fastapi import FastAPI, Request, Form, HTTPException
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from app.config import settings
from app.database import init_db, get_db, utcnow
from app.security import (
    COOKIE, verify_password, make_session_cookie, read_session,
    get_current_user, require_role, check_csrf,
)
from app.services.bootstrap import seed_all

app = FastAPI(title=settings.APP_NAME)
templates = Jinja2Templates(directory=str(settings.BASE_DIR / "app" / "templates"))
app.mount("/static", StaticFiles(directory=str(settings.BASE_DIR / "app" / "static")), name="static")


@app.on_event("startup")
def startup():
    conn = init_db()
    if settings.SEED_DEMO_DATA:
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
    proposals = [dict(r) for r in conn.execute("SELECT * FROM proposals WHERE owner_id=? ORDER BY created_at DESC", (user["id"],)).fetchall()]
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
    if user["role"] == "employee" and p["owner_id"] != user["id"]:
        audit(conn, user["id"], "ACCESS_DENIED", "proposal", proposal_id, "Employee attempted to view another employee's proposal")
        conn.close()
        raise HTTPException(status_code=403, detail="Forbidden: you may only view your own proposals")
    reviews = [dict(r) for r in conn.execute(
        "SELECT rv.*, u.display_name AS reviewer_name FROM reviews rv JOIN users u ON u.id=rv.reviewer_id WHERE rv.proposal_id=? ORDER BY rv.created_at DESC",
        (proposal_id,),
    ).fetchall()]
    conn.close()
    return render(request, "proposal_detail.html", f"Proposal {proposal_id}", user=user, p=p, reviews=reviews)


@app.get("/supervisor")
def supervisor_dashboard(request: Request):
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["supervisor"])
    proposals = [dict(r) for r in conn.execute("SELECT * FROM proposals ORDER BY created_at DESC").fetchall()]
    reviews = [dict(r) for r in conn.execute("SELECT * FROM reviews ORDER BY created_at DESC LIMIT 20").fetchall()]
    conn.close()
    return render(request, "supervisor.html", "Review Queue", user=user, proposals=proposals, reviews=reviews)


@app.post("/supervisor/proposals/{proposal_id}/decision")
def supervisor_decision(proposal_id: str, request: Request, decision: str = Form(...), comments: str = Form(""), csrf_token: str = Form(...)):
    check_csrf(request, csrf_token)
    conn = get_db()
    user = get_current_user(request, conn)
    require_role(user, ["supervisor"])
    allowed = {"Verified — Ready for Delivery", "Needs Revision", "Insufficient Supporting Evidence"}
    if decision not in allowed:
        conn.close()
        raise HTTPException(status_code=400, detail="Invalid decision")
    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    if not p:
        conn.close()
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p["assigned_reviewer_id"] is not None and p["assigned_reviewer_id"] != user["id"]:
        conn.close()
        raise HTTPException(status_code=403, detail="Forbidden: not assigned as reviewer for this proposal")
    conn.execute(
        "INSERT INTO reviews (proposal_id, reviewer_id, decision, comments, created_at) VALUES (?,?,?,?,?)",
        (proposal_id, user["id"], decision, comments.strip(), utcnow()),
    )
    new_status = "Verified" if decision.startswith("Verified") else ("Needs Revision" if decision == "Needs Revision" else "Clarification Required")
    conn.execute("UPDATE proposals SET status=? WHERE id=?", (new_status, proposal_id))
    audit(conn, user["id"], "REVIEW_DECISION", "proposal", proposal_id, decision)
    conn.close()
    return RedirectResponse("/supervisor", status_code=303)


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
    if p["status"] != "Draft":
        conn.close()
        raise HTTPException(status_code=409, detail="Only Draft proposals can be deleted; reviewed proposals are preserved")
    conn.execute("DELETE FROM proposals WHERE id=?", (proposal_id,))
    audit(conn, user["id"], "DELETE_PROPOSAL", "proposal", proposal_id, p["title"])
    conn.close()
    return RedirectResponse("/employee", status_code=303)

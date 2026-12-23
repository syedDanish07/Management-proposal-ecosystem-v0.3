"""Document generation for Company A — Management Proposal Ecosystem.

Renders a proposal (answers, evidence, review decisions, latest draft) to PDF
and DOCX. Unverified proposals carry a DRAFT — NOT VERIFIED banner.
"""
import io
from datetime import datetime, timezone

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer


def _collect(conn, proposal_id):
    p = conn.execute(
        "SELECT p.*, u.display_name, u.email, u.department AS owner_dept "
        "FROM proposals p JOIN users u ON u.id=p.owner_id WHERE p.id=?",
        (proposal_id,),
    ).fetchone()
    if not p:
        return None
    answers = {r["req_code"]: r["answer"] for r in conn.execute(
        "SELECT req_code, answer FROM proposal_answers WHERE proposal_id=?", (proposal_id,)
    ).fetchall()}
    reqs = [dict(r) for r in conn.execute("SELECT * FROM requirement_definitions ORDER BY code").fetchall()]
    evidence = [dict(r) for r in conn.execute(
        "SELECT * FROM evidence WHERE proposal_id=? ORDER BY req_code, id", (proposal_id,)
    ).fetchall()]
    reviews = [dict(r) for r in conn.execute(
        "SELECT rv.*, u.display_name AS reviewer_name FROM reviews rv JOIN users u ON u.id=rv.reviewer_id "
        "WHERE rv.proposal_id=? ORDER BY rv.created_at ASC", (proposal_id,)
    ).fetchall()]
    draft = conn.execute(
        "SELECT * FROM draft_versions WHERE proposal_id=? ORDER BY version DESC LIMIT 1", (proposal_id,)
    ).fetchone()
    return {"p": dict(p), "answers": answers, "reqs": reqs, "evidence": evidence,
            "reviews": reviews, "draft": dict(draft) if draft else None}


def _status_banner(p):
    if p["status"] == "Verified":
        return "HUMAN-VERIFIED PROPOSAL — for management consideration (not an authorisation to spend or implement)"
    return f"DRAFT — NOT VERIFIED (current status: {p['status']})"


def _lines(data):
    p = data["p"]
    out = []
    out.append(("h1", "Management Proposal"))
    out.append(("p", _status_banner(p)))
    out.append(("p", f"Proposal reference: {p['id']}"))
    out.append(("p", f"Title: {p['title']}"))
    out.append(("p", f"Author: {p['display_name']} ({p['email']})"))
    out.append(("p", f"Department: {p['owner_dept']}"))
    out.append(("p", f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}"))
    out.append(("h2", "Proposal content (REQ-01–REQ-10)"))
    for r in data["reqs"]:
        out.append(("h3", f"{r['code']} — {r['question']}"))
        out.append(("p", f"Framework: {r['framework']} | Type: {r['requirement_type']}"))
        out.append(("p", data["answers"].get(r["code"]) or "(no answer)"))
        ev = [e for e in data["evidence"] if e["req_code"] == r["code"]]
        for e in ev:
            if e["kind"] == "link":
                out.append(("p", f"Evidence (link): {e['link_url']}"))
            else:
                out.append(("p", f"Evidence (file): {e['original_name']}"))
    if data["draft"]:
        out.append(("h2", f"Latest generated draft (v{data['draft']['version']})"))
        out.append(("p", "SIMULATED — NOT A REAL AI ASSESSMENT" if data["draft"]["is_simulated"] else "Generated draft"))
        out.append(("pre", data["draft"]["content"]))
    out.append(("h2", "Review decisions"))
    if not data["reviews"]:
        out.append(("p", "(no decisions recorded)"))
    for rv in data["reviews"]:
        out.append(("p", f"{rv['created_at']} — {rv['reviewer_name']}: {rv['decision']}. {rv['comments'] or ''}"))
    return out


def to_pdf(data) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []
    for kind, text in _lines(data):
        if kind == "h1":
            story.append(Paragraph(text, styles["Title"]))
        elif kind == "h2":
            story.append(Paragraph(text, styles["Heading2"]))
        elif kind == "h3":
            story.append(Paragraph(text, styles["Heading3"]))
        elif kind == "pre":
            safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("\n", "<br/>")
            story.append(Paragraph(safe, styles["Code"]))
        else:
            story.append(Paragraph(text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"), styles["BodyText"]))
        story.append(Spacer(1, 4))
    doc.build(story)
    return buf.getvalue()


def to_docx(data) -> bytes:
    doc = Document()
    for kind, text in _lines(data):
        if kind == "h1":
            doc.add_heading(text, level=0)
        elif kind == "h2":
            doc.add_heading(text, level=1)
        elif kind == "h3":
            doc.add_heading(text, level=2)
        else:
            doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

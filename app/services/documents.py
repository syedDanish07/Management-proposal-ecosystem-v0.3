"""Document generation for Company A — Management Proposal Ecosystem.

Renders the proposal (answers, evidence, review decisions, latest draft) to
PDF and DOCX. The generated draft is parsed as lightweight Markdown so
headings, bullets and pipe tables appear as real formatted content.
Unverified proposals carry a DRAFT — NOT VERIFIED banner.
"""
import io
import re
from datetime import datetime, timezone

from docx import Document
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors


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


def _strip_md(text):
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    t = re.sub(r"`(.+?)`", r"\1", t)
    return t


def _parse_markdown_blocks(md):
    """Very small parser: yields ('h1'|'h2'|'h3'|'p'|'li'|'table', value)."""
    lines = (md or "").splitlines()
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            i += 1
            continue
        if s.startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[i + 1]):
            header = [c.strip() for c in s.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            yield ("table", (header, rows))
            continue
        if s.startswith("### "):
            yield ("h3", _strip_md(s[4:]))
        elif s.startswith("## "):
            yield ("h2", _strip_md(s[3:]))
        elif s.startswith("# "):
            yield ("h1", _strip_md(s[2:]))
        elif s.startswith(">"):
            yield ("p", _strip_md(s.lstrip("> ").strip()))
        elif s.startswith("- ") or s.startswith("* "):
            yield ("li", _strip_md(s[2:]))
        else:
            yield ("p", _strip_md(s))
        i += 1


def _build_lines(data):
    """Yield block tuples for the whole document (pages + answers + draft + reviews)."""
    p = data["p"]
    yield ("h1", "Management Proposal")
    yield ("p", _status_banner(p))
    yield ("p", f"Proposal reference: {p['id']}")
    yield ("p", f"Title: {p['title']}")
    yield ("p", f"Author: {p['display_name']} ({p['email']})")
    yield ("p", f"Department: {p['owner_dept']}")
    yield ("p", f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
    if p.get("status") == "Verified":
        yield ("h2", "Verification summary")
        yield ("p", verification_summary(data))
    yield ("h2", "Proposal content (REQ-01–REQ-10)")
    for r in data["reqs"]:
        yield ("h3", f"{r['code']} — {r['question']}")
        yield ("p", f"Framework: {r['framework']} | Type: {r['requirement_type']}")
        yield ("p", data["answers"].get(r["code"]) or "(no answer)")
        for e in [e for e in data["evidence"] if e["req_code"] == r["code"]]:
            if e["kind"] == "link":
                yield ("p", f"Evidence (link): {e['link_url']}")
            else:
                yield ("p", f"Evidence (file): {e['original_name']}")
    if data["draft"]:
        yield ("h2", f"Latest generated draft (v{data['draft']['version']})")
        yield ("p", "SIMULATED — NOT A REAL AI ASSESSMENT" if data["draft"]["is_simulated"] else "Generated draft")
        for block in _parse_markdown_blocks(data["draft"]["content"]):
            yield block
    yield ("h2", "Review decisions")
    if not data["reviews"]:
        yield ("p", "(no decisions recorded)")
    for rv in data["reviews"]:
        yield ("p", f"{rv['created_at']} — {rv['reviewer_name']}: {rv['decision']}. {rv['comments'] or ''}")


def to_pdf(data) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=2*cm, rightMargin=2*cm, topMargin=2*cm, bottomMargin=2*cm)
    styles = getSampleStyleSheet()
    story = []

    def esc(t):
        return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    for kind, val in _build_lines(data):
        if kind == "h1":
            story.append(Paragraph(esc(val), styles["Title"]))
        elif kind == "h2":
            story.append(Paragraph(esc(val), styles["Heading2"]))
        elif kind == "h3":
            story.append(Paragraph(esc(val), styles["Heading3"]))
        elif kind == "li":
            story.append(Paragraph("• " + esc(val), styles["BodyText"]))
        elif kind == "table":
            header, rows = val
            cell = [[Paragraph(esc(c), styles["BodyText"]) for c in header]]
            for r in rows:
                cell.append([Paragraph(esc(c), styles["BodyText"]) for c in r])
            t = Table(cell, hAlign="LEFT")
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            story.append(t)
        else:
            text = esc(val).replace("\n", "<br/>")
            story.append(Paragraph(text, styles["BodyText"]))
        story.append(Spacer(1, 4))
    doc.build(story)
    return buf.getvalue()


def to_docx(data) -> bytes:
    doc = Document()
    for kind, val in _build_lines(data):
        if kind == "h1":
            doc.add_heading(val, level=0)
        elif kind == "h2":
            doc.add_heading(val, level=1)
        elif kind == "h3":
            doc.add_heading(val, level=2)
        elif kind == "li":
            doc.add_paragraph(val, style="List Bullet")
        elif kind == "table":
            header, rows = val
            table = doc.add_table(rows=1, cols=len(header))
            table.style = "Table Grid"
            for i, c in enumerate(header):
                table.rows[0].cells[i].text = c
            for r in rows:
                cells = table.add_row().cells
                for i, c in enumerate(r):
                    cells[i].text = c
        else:
            doc.add_paragraph(val)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()

def _first_sentence(text: str, limit: int = 160) -> str:
    t = (text or "").strip().replace("\n", " ")
    if not t:
        return ""
    for sep in (". ", "? ", "! "):
        i = t.find(sep)
        if 0 < i < limit:
            return t[:i + 1].strip()
    return t[:limit].strip() + ("…" if len(t) > limit else "")


def verification_summary(data) -> str:
    """Plain-English paragraph summarising the verified proposal.

    Built only from what the employee wrote and the recorded decision —
    never invents facts. Returns an empty string if there is nothing to say.
    """
    p = data["p"]
    a = data["answers"]
    reviews = data.get("reviews") or []
    last = reviews[-1] if reviews else None

    parts = []
    head = f"Proposal {p['id']} ({p['title']})"
    if last and last.get("decision"):
        head += f" was {last['decision'].split(' — ')[0].lower()} by {last.get('reviewer_name', 'a supervisor')}"
    else:
        head += f" by {p.get('display_name', 'the author')}"
    parts.append(head + ".")

    for code, label in [("REQ-01", "It addresses"), ("REQ-02", "Objective")]:
        txt = _first_sentence(a.get(code, ""))
        if txt:
            parts.append(f"{label}: {txt}")

    cost = _first_sentence(a.get("REQ-07", ""), 200)
    if cost:
        parts.append(f"Estimated cost / funding: {cost}")

    timeline = _first_sentence(a.get("REQ-09", ""), 200)
    if timeline:
        parts.append(f"Timeline: {timeline}")

    success = _first_sentence(a.get("REQ-10", ""), 200)
    if success:
        parts.append(f"Success will be measured by: {success}")

    if p.get("status") == "Verified":
        parts.append("This is a human-verified proposal for management consideration — not an authorisation to spend or implement.")

    return " ".join(parts)

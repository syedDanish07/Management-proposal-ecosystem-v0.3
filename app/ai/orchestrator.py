"""Runs the three Skill Files through the configured AI provider and stores outputs."""
from app.ai.skill_loader import load_skill_files
from app.ai.providers.simulated import SimulatedProvider
from app.database import utcnow


def get_provider():
    # To connect a real provider later, return it here — no other changes needed.
    return SimulatedProvider()


def run_pipeline(conn, proposal_id: str) -> dict:
    texts, combined_sha = load_skill_files(conn)
    provider = get_provider()

    p = conn.execute("SELECT * FROM proposals WHERE id=?", (proposal_id,)).fetchone()
    answers = {r["req_code"]: r["answer"] for r in conn.execute(
        "SELECT req_code, answer FROM proposal_answers WHERE proposal_id=?", (proposal_id,)
    ).fetchall()}
    inputs = {"title": p["title"], **answers}

    draft = provider.generate_draft(inputs, texts["management_proposal_v0_1.md"])
    findings = provider.critique(draft, p["title"], texts["critique_skill_file_v0_1.md"])
    report = provider.verify_and_format(draft, findings, texts["formatting_verification_skill_file_v0_1.md"])

    next_version = (conn.execute(
        "SELECT COALESCE(MAX(version),0)+1 AS v FROM draft_versions WHERE proposal_id=?", (proposal_id,)
    ).fetchone()["v"])
    conn.execute(
        "INSERT INTO draft_versions (proposal_id, version, content, provider, is_simulated, skill_files_sha, created_at) VALUES (?,?,?,?,?,?,?)",
        (proposal_id, next_version, draft, provider.provider_id, int(provider.is_simulated), combined_sha, utcnow()),
    )
    for f in findings:
        conn.execute(
            "INSERT INTO critique_findings (proposal_id, draft_version, issue_id, severity, location, category, finding, remediation, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (proposal_id, next_version, f["issue_id"], f["severity"], f["location"], f["category"], f["finding"], f["remediation"], utcnow()),
        )
    import json
    conn.execute(
        "INSERT INTO verification_reports (proposal_id, draft_version, gate_status, summary, checklist_json, directives_json, is_simulated, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (proposal_id, next_version, report["gate_status"], report["summary"],
         json.dumps(report["checklist"]), json.dumps(report["directives"]), int(provider.is_simulated), utcnow()),
    )
    conn.commit()
    return {"version": next_version, "gate_status": report["gate_status"], "is_simulated": provider.is_simulated}

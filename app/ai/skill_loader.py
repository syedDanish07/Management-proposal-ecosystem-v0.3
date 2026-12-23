"""Loads Skill Files: active version if set, otherwise the original byte-for-byte."""
import hashlib
from pathlib import Path
from app.config import settings

SKILL_FILES = [
    "management_proposal_v0_1.md",
    "critique_skill_file_v0_1.md",
    "formatting_verification_skill_file_v0_1.md",
]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_skill_files(conn=None) -> tuple[dict[str, str], str]:
    """Returns (filename -> text, combined_hash).

    Precedence: an active row in skill_file_versions for that filename, else
    the original file in resources/skill_files/ (read untouched).
    """
    texts = {}
    hashes = []
    for name in SKILL_FILES:
        used_version = None
        content = None
        if conn is not None:
            row = conn.execute(
                "SELECT version_label, content FROM skill_file_versions WHERE filename=? AND is_active=1 ORDER BY id DESC LIMIT 1",
                (name,),
            ).fetchone()
            if row:
                used_version = row["version_label"]
                content = row["content"]
        if content is None:
            p = settings.SKILL_FILES_DIR / name
            if not p.exists():
                raise FileNotFoundError(f"Skill file missing: {p}")
            data = p.read_bytes()
            content = data.decode("utf-8")
            digest = _sha256_bytes(data)
        else:
            digest = _sha256_bytes(content.encode("utf-8"))
        texts[name] = content
        label = used_version or "original"
        hashes.append(f"{name}@{label}:{digest}")
    return texts, hashlib.sha256("|".join(hashes).encode()).hexdigest()

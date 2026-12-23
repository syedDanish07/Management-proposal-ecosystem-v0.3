"""Loads the original Skill Files byte-for-byte and records their SHA-256 hashes."""
import hashlib
from pathlib import Path
from app.config import settings

SKILL_FILES = [
    "management_proposal_v0_1.md",
    "critique_skill_file_v0_1.md",
    "formatting_verification_skill_file_v0_1.md",
]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_skill_files() -> tuple[dict[str, str], str]:
    """Returns (filename -> text, combined_hash). Reads originals untouched."""
    texts = {}
    hashes = []
    for name in SKILL_FILES:
        p = settings.SKILL_FILES_DIR / name
        if not p.exists():
            raise FileNotFoundError(f"Skill file missing: {p}")
        texts[name] = p.read_text(encoding="utf-8")
        hashes.append(f"{name}:{_sha256(p)}")
    return texts, hashlib.sha256("|".join(hashes).encode()).hexdigest()

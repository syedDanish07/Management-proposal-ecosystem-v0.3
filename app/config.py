"""Company A — Management Proposal Ecosystem: application configuration.

This is a personal internship training project. It is not an official
Yayasan Sarawak system and is not endorsed by or deployed for Yayasan Sarawak.
Company A is a fictional organisation used for training and demonstration.
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env_file = BASE_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv()


class Settings:
    BASE_DIR: Path = BASE_DIR
    APP_NAME: str = os.getenv("APP_NAME", "Company A — Management Proposal Ecosystem")
    APP_ENV: str = os.getenv("APP_ENV", "development")
    APP_VERSION: str = "0.1.0-m0"
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-only-change-me-in-production-0123456789")
    SESSION_HTTPS_ONLY: bool = os.getenv("SESSION_HTTPS_ONLY", "false").lower() == "true"
    SESSION_MAX_AGE_SECONDS: int = int(os.getenv("SESSION_MAX_AGE_SECONDS", "28800"))
    SEED_DEMO_DATA: bool = os.getenv("SEED_DEMO_DATA", "true").lower() == "true"
    MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    DB_PATH: Path = BASE_DIR / os.getenv("MPE_DB_PATH", "data/proposal_ecosystem.db")
    SKILL_FILES_DIR: Path = BASE_DIR / "resources" / "skill_files"
    KNOWLEDGE_BASE_DIR: Path = BASE_DIR / "resources" / "knowledge_base"
    SOURCE_DOCS_DIR: Path = BASE_DIR / "resources" / "source_documents"
    PRIVATE_UPLOADS_DIR: Path = BASE_DIR / "private_uploads"


settings = Settings()
